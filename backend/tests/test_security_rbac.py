from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.main import app
from app.seed import bootstrap_production_org
from tests.conftest import TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/org/login", json={"email": email, "password": password})


def test_clean_production_bootstrap_has_zero_demo_projects():
    # Isolated in-memory check via separate clean PostgreSQL schema/DB behavior verified on bootstrap_production_org
    from tests.conftest import TEST_DB_URL
    from sqlalchemy import text

    eng = create_engine(TEST_DB_URL, future=True)
    # Use a temporary schema inside test DB to prove bootstrap_production_org seeds 0 projects & 1 Admin user
    with eng.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS clean_boot_check"))
    eng_schema = create_engine(TEST_DB_URL, execution_options={"schema_translate_map": {None: "clean_boot_check"}}, future=True)
    Base.metadata.create_all(bind=eng_schema)
    Session = sessionmaker(bind=eng_schema, autoflush=False, autocommit=False, future=True)
    with Session() as db:
        bootstrap_production_org(db)
        users = db.execute(text("SELECT role FROM clean_boot_check.users")).fetchall()
        projs = db.execute(text("SELECT project_id FROM clean_boot_check.project")).fetchall()
        assert len(users) == 1 and users[0][0] == "ADMIN"
        assert len(projs) == 0


def test_lockout_token_version_rate_limit_sod_project_scope_and_uploads():
    with TestClient(app) as client:
        admin_tok = _login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

        # 1. Admin creates 2 PMs and 2 Site Engineers (weak passwords rejected)
        weak = client.post("/api/org/users", headers=admin_hdr, json={
            "email": "weak@actionbuilders.ae",
            "full_name": "Weak",
            "password": "123",
            "role": "SITE_ENGINEER",
        })
        assert weak.status_code == 400

        assert client.post("/api/org/users", headers=admin_hdr, json={
            "email": "pm1.sec@actionbuilders.ae", "full_name": "PM One", "password": "Strong@123", "role": "PROJECT_MANAGER"
        }).status_code == 200
        pm2 = client.post("/api/org/users", headers=admin_hdr, json={
            "email": "pm2.sec@actionbuilders.ae", "full_name": "PM Two", "password": "Strong@123", "role": "PROJECT_MANAGER"
        }).json()
        eng_in = client.post("/api/org/users", headers=admin_hdr, json={
            "email": "eng.in@actionbuilders.ae", "full_name": "Assigned Eng", "password": "Strong@123", "role": "SITE_ENGINEER"
        }).json()
        assert client.post("/api/org/users", headers=admin_hdr, json={
            "email": "eng.out@actionbuilders.ae", "full_name": "Unassigned Eng", "password": "Strong@123", "role": "SITE_ENGINEER"
        }).status_code == 200

        # 2. Setup customer & project by PM1 -> PM2 also assigned; Eng_in assigned; Eng_out NOT assigned
        pm1_tok = _login(client, "pm1.sec@actionbuilders.ae", "Strong@123").json()["access_token"]
        pm1_hdr = {"Authorization": f"Bearer {pm1_tok}"}
        pm2_tok = _login(client, "pm2.sec@actionbuilders.ae", "Strong@123").json()["access_token"]
        pm2_hdr = {"Authorization": f"Bearer {pm2_tok}"}
        eng_in_tok = _login(client, "eng.in@actionbuilders.ae", "Strong@123").json()["access_token"]
        eng_in_hdr = {"Authorization": f"Bearer {eng_in_tok}"}
        eng_out_tok = _login(client, "eng.out@actionbuilders.ae", "Strong@123").json()["access_token"]
        eng_out_hdr = {"Authorization": f"Bearer {eng_out_tok}"}

        cust = client.post("/api/org/customers", headers=admin_hdr, json={
            "customer_code": "C-SEC-1", "legal_name": "Sec Client LLC"
        }).json()
        proj = client.post("/api/org/projects", headers=pm1_hdr, json={
            "customer_id": cust["customer_id"], "branch_id": 1, "project_code": "SEC-PRJ-1", "project_name": "Security Tower"
        }).json()
        pid = proj["project_id"]

        assert client.post(f"/api/org/projects/{pid}/members", headers=pm1_hdr, json={"user_id": pm2["user_id"], "project_role": "PROJECT_MANAGER"}).status_code == 200
        assert client.post(f"/api/org/projects/{pid}/members", headers=pm1_hdr, json={"user_id": eng_in["user_id"], "project_role": "SITE_ENGINEER"}).status_code == 200

        # 3. Project Scoping & RBAC enforcement
        assert any(p["project_id"] == pid for p in client.get("/api/org/projects", headers=eng_in_hdr).json())
        assert not any(p["project_id"] == pid for p in client.get("/api/org/projects", headers=eng_out_hdr).json())
        assert client.get(f"/api/stage12/bundle?project_id={pid}", headers=eng_out_hdr).status_code == 403
        assert client.get("/api/stage56/bundle", headers=eng_in_hdr).status_code == 403
        assert client.get("/api/governance/audit-events", headers=eng_in_hdr).status_code == 403

        # 4. Segregation of Duties: PM1 cannot approve their own BOQ, PM2 can!
        boq = client.post("/api/stage12/boqs", headers=pm1_hdr, json={
            "project_id": pid,
            "revision_no": 1,
            "title": "SoD Test BOQ",
            "items": [{"item_no": "1", "cost_type": "LABOUR", "description": "Crew", "quantity": 10, "uom": "Hrs", "rate": 50, "sell_rate": 70}],
        }).json()
        self_app = client.post(f"/api/stage12/boqs/{boq['boq_revision_id']}/decision", headers=pm1_hdr, json={"decision": "APPROVED"})
        assert self_app.status_code == 403
        peer_app = client.post(f"/api/stage12/boqs/{boq['boq_revision_id']}/decision", headers=pm2_hdr, json={"decision": "APPROVED"})
        assert peer_app.status_code == 200

        # 5. File Upload magic-bytes validation + ProjectMember download check
        bad_up = client.post(
            "/api/files/upload",
            headers=eng_in_hdr,
            data={"project_id": str(pid), "entity_type": "GRN"},
            files={"file": ("fake.jpg", b"not-a-real-jpeg-binary", "image/jpeg")},
        )
        assert bad_up.status_code == 400

        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        ok_up = client.post(
            "/api/files/upload",
            headers=eng_in_hdr,
            data={"project_id": str(pid), "entity_type": "DAILY_PROGRESS"},
            files={"file": ("site_photo.png", png_bytes, "image/png")},
        )
        assert ok_up.status_code == 200, ok_up.text
        att_url = ok_up.json()["url"]

        assert client.get(att_url, headers=eng_in_hdr).status_code == 200
        assert client.get(att_url, headers=eng_out_hdr).status_code == 403

        # Cross-project attachment reuse must fail on Daily Progress
        proj2 = client.post("/api/org/projects", headers=admin_hdr, json={
            "customer_id": cust["customer_id"], "branch_id": 1, "project_code": "SEC-PRJ-2", "project_name": "Other Tower"
        }).json()
        pid2 = proj2["project_id"]
        act2 = client.post(
            "/api/stage12/activities",
            headers=admin_hdr,
            json={"project_id": pid2, "activity_code": "ACT-S2", "name": "Other Project Act"},
        ).json()
        wo2 = client.post(
            "/api/stage34/work-orders",
            headers=admin_hdr,
            json={"project_id": pid2, "activity_id": act2["activity_id"], "work_order_no": "WO-SEC-2", "description": "Other", "planned_qty": 10, "uom": "Hrs"},
        ).json()
        assert client.post(f"/api/stage34/work-orders/{wo2['work_order_id']}/approve", headers=admin_hdr).status_code == 200
        cross_dp = client.post(
            "/api/stage34/daily-progress",
            headers=admin_hdr,
            json={"work_order_id": wo2["work_order_id"], "work_date": "2026-12-01", "output_qty": 2, "evidence_ref": att_url},
        )
        assert cross_dp.status_code == 400

        # 6. Instant token revocation on deactivation + change-password
        assert client.get("/api/org/me", headers=eng_in_hdr).status_code == 200
        deact = client.patch(f"/api/org/users/{eng_in['user_id']}", headers=admin_hdr, json={"is_active": False})
        assert deact.status_code == 200
        assert client.get("/api/org/me", headers=eng_in_hdr).status_code == 401

        # Password change revokes old token immediately
        chpw = client.post("/api/org/change-password", headers=pm2_hdr, json={"current_password": "Strong@123", "new_password": "NewStrong@456"})
        assert chpw.status_code == 200
        new_pm2_tok = chpw.json()["access_token"]
        assert client.get("/api/org/me", headers=pm2_hdr).status_code == 401
        assert client.get("/api/org/me", headers={"Authorization": f"Bearer {new_pm2_tok}"}).status_code == 200

        # 7. DB-backed login rate limiting (5 failures -> 429)
        for _ in range(5):
            r_fail = _login(client, "pm1.sec@actionbuilders.ae", "WrongPass9!")
            assert r_fail.status_code in (401, 429)
        r_blocked = _login(client, "pm1.sec@actionbuilders.ae", "Strong@123")
        assert r_blocked.status_code == 429

        # 8. Privilege escalation guard: MANAGEMENT_APPROVER cannot manage users or reset ADMIN password
        mgmt = client.post("/api/org/users", headers=admin_hdr, json={
            "email": "mgmt.sec@actionbuilders.ae", "full_name": "Mgmt Approver", "password": "Strong@123", "role": "MANAGEMENT_APPROVER", "branch_id": 1,
        }).json()
        mgmt_tok = _login(client, "mgmt.sec@actionbuilders.ae", "Strong@123").json()["access_token"]
        mgmt_hdr = {"Authorization": f"Bearer {mgmt_tok}"}

        assert client.post("/api/org/users", headers=mgmt_hdr, json={
            "email": "rogue@actionbuilders.ae", "full_name": "Rogue", "password": "Strong@123", "role": "ADMIN", "branch_id": 1,
        }).status_code == 403
        assert client.patch("/api/org/users/1", headers=mgmt_hdr, json={"new_password": "Hacked@123"}).status_code == 403
        assert client.patch("/api/org/users/1", headers=mgmt_hdr, json={"is_active": False}).status_code == 403
        assert client.patch(f"/api/org/users/{mgmt['user_id']}", headers=mgmt_hdr, json={"role": "ADMIN"}).status_code == 403


def test_master_data_field_level_rbac_and_finance_rate_notifications():
    with TestClient(app) as client:
        admin_tok = _login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

        def mk_user(email: str, name: str, role: str):
            u = client.post(
                "/api/org/users",
                headers=admin_hdr,
                json={"email": email, "full_name": name, "password": "Strong@123", "role": role, "branch_id": 1},
            ).json()
            tok = _login(client, email, "Strong@123").json()["access_token"]
            return u, {"Authorization": f"Bearer {tok}"}

        _, pm_hdr = mk_user("pm.rbac@actionbuilders.ae", "PM Master", "PROJECT_MANAGER")
        _, fin_hdr = mk_user("fin.rbac@actionbuilders.ae", "Finance Master", "FINANCE")
        _, proc_hdr = mk_user("proc.rbac@actionbuilders.ae", "Procurement Master", "PROCUREMENT_OFFICER")
        _, qs_hdr = mk_user("qs.rbac@actionbuilders.ae", "QS Master", "ESTIMATOR_QS")
        _, sk_hdr = mk_user("sk.rbac@actionbuilders.ae", "Storekeeper Master", "STOREKEEPER")
        _, mgmt_hdr = mk_user("mgmt.rbac@actionbuilders.ae", "Mgmt Oversight", "MANAGEMENT_APPROVER")

        # 1. Clients: PM can create (without TRN/terms), MANAGEMENT_APPROVER cannot, only FINANCE+ADMIN can edit
        assert client.post("/api/org/customers", headers=mgmt_hdr, json={"customer_code": "C-MGMT", "legal_name": "Mgmt Blocked"}).status_code == 403
        assert client.post("/api/org/customers", headers=pm_hdr, json={"customer_code": "C-PM-TRN", "legal_name": "PM TRN Blocked", "trn": "100111222333444"}).status_code == 403

        pm_cust = client.post("/api/org/customers", headers=pm_hdr, json={"customer_code": "C-PM-01", "legal_name": "PM Onboarded Client"})
        assert pm_cust.status_code == 200, pm_cust.text
        cid = pm_cust.json()["customer_id"]
        assert pm_cust.json()["billing_terms"] == "Pending Finance Terms"

        assert client.patch(f"/api/org/customers/{cid}", headers=pm_hdr, json={"billing_terms": "Net 60"}).status_code == 403
        assert client.patch(f"/api/org/customers/{cid}", headers=mgmt_hdr, json={"legal_name": "Nope"}).status_code == 403
        assert client.patch(f"/api/org/customers/{cid}", headers=fin_hdr, json={"trn": "12345"}).status_code == 400

        fin_cust = client.patch(
            f"/api/org/customers/{cid}",
            headers=fin_hdr,
            json={"trn": "100999888777666", "billing_terms": "Net 45 Days", "status": "ACTIVE"},
        )
        assert fin_cust.status_code == 200, fin_cust.text
        assert fin_cust.json()["trn"] == "100999888777666"

        # 2. Suppliers: Procurement onboards; only FINANCE+ADMIN verify trn_status & payment_terms
        assert client.post("/api/stage12/suppliers", headers=pm_hdr, json={"supplier_code": "S-PM", "legal_name": "PM Blocked"}).status_code == 403
        assert client.post("/api/stage12/suppliers", headers=mgmt_hdr, json={"supplier_code": "S-MG", "legal_name": "Mgmt Blocked"}).status_code == 403
        assert client.post("/api/stage12/suppliers", headers=proc_hdr, json={"supplier_code": "S-PR-TRN", "legal_name": "Proc TRN Blocked", "trn_status": "VERIFIED"}).status_code == 403

        sup = client.post("/api/stage12/suppliers", headers=proc_hdr, json={"supplier_code": "S-PR-01", "legal_name": "Gulf Materials Co", "is_subcontractor": False})
        assert sup.status_code == 200, sup.text
        sid = sup.json()["supplier_id"]
        assert sup.json()["trn_status"] == "PENDING"
        assert sup.json()["approval_status"] == "PENDING_FINANCE"

        assert client.patch(f"/api/stage12/suppliers/{sid}", headers=proc_hdr, json={"trn_status": "VERIFIED"}).status_code == 403
        assert client.patch(f"/api/stage12/suppliers/{sid}", headers=proc_hdr, json={"payment_terms": "Net 90"}).status_code == 403
        assert client.patch(f"/api/stage12/suppliers/{sid}", headers=proc_hdr, json={"approval_status": "APPROVED"}).status_code == 403
        assert client.patch(f"/api/stage12/suppliers/{sid}", headers=proc_hdr, json={"legal_name": "Gulf Materials Trading LLC"}).status_code == 200

        fin_sup = client.patch(f"/api/stage12/suppliers/{sid}", headers=fin_hdr, json={"trn_status": "VERIFIED", "payment_terms": "Net 30 Days"})
        assert fin_sup.status_code == 200
        assert fin_sup.json()["approval_status"] == "APPROVED"

        # 3. Materials: Procurement/Storekeeper manage catalog only; QS/Finance/Admin set standard_rate & norms
        assert client.post("/api/stage12/materials", headers=pm_hdr, json={"item_code": "MAT-PM", "description": "Blocked", "base_uom": "Kg"}).status_code == 403
        assert client.post("/api/stage12/materials", headers=sk_hdr, json={"item_code": "MAT-SK-R", "description": "Blocked Rate", "base_uom": "Kg", "standard_rate": 50}).status_code == 403

        mat = client.post("/api/stage12/materials", headers=proc_hdr, json={"item_code": "MAT-PR-01", "description": "Deformed Bar", "base_uom": "Kg"})
        assert mat.status_code == 200
        mid = mat.json()["material_id"]
        assert float(mat.json()["standard_rate"]) == 0.0

        assert client.patch(f"/api/stage12/materials/{mid}", headers=proc_hdr, json={"standard_rate": 4.25}).status_code == 403
        assert client.patch(f"/api/stage12/materials/{mid}", headers=sk_hdr, json={"description": "Deformed Steel Bar 12mm"}).status_code == 200
        assert client.patch(f"/api/stage12/materials/{mid}", headers=qs_hdr, json={"standard_rate": 3.4, "wastage_norm_pct": 4.0}).status_code == 200

        # 4. Employees & Notifications: PM creates without rate -> ADMIN & FINANCE see pending notification -> FINANCE sets rate
        assert client.post("/api/stage34/employees", headers=mgmt_hdr, json={"branch_id": 1, "employee_code": "EMP-MG", "full_name": "Mgmt Blocked", "trade": "Mason"}).status_code == 403
        assert client.post("/api/stage34/employees", headers=pm_hdr, json={"branch_id": 1, "employee_code": "EMP-PM-R", "full_name": "PM Rate Blocked", "trade": "Mason", "hourly_cost_rate": 45}).status_code == 403

        emp = client.post("/api/stage34/employees", headers=pm_hdr, json={"branch_id": 1, "employee_code": "EMP-PM-01", "full_name": "Pending Rate Worker", "trade": "Steel Fixer"})
        assert emp.status_code == 200, emp.text
        eid = emp.json()["employee_id"]
        assert float(emp.json()["hourly_cost_rate"]) == 0.0

        # PM can edit non-rate fields, blocked from hourly_cost_rate
        assert client.patch(f"/api/stage34/employees/{eid}", headers=pm_hdr, json={"hourly_cost_rate": 55}).status_code == 403
        assert client.patch(f"/api/stage34/employees/{eid}", headers=pm_hdr, json={"trade": "Senior Steel Fixer"}).status_code == 200

        # Admin and Finance both receive notification via dashboard pending_actions
        fin_dash = client.get("/api/stage56/dashboard", headers=fin_hdr).json()
        admin_dash = client.get("/api/stage56/dashboard", headers=admin_hdr).json()
        pm_dash = client.get("/api/stage56/dashboard", headers=pm_hdr).json()
        assert any(e["employee_id"] == eid for e in fin_dash["pending_actions"]["employee_rates"])
        assert any(e["employee_id"] == eid for e in admin_dash["pending_actions"]["employee_rates"])
        assert pm_dash["pending_actions"]["total"] == 0

        # Finance sets hourly_cost_rate -> clears pending notification
        fin_emp = client.patch(f"/api/stage34/employees/{eid}", headers=fin_hdr, json={"hourly_cost_rate": 38.5})
        assert fin_emp.status_code == 200
        assert float(fin_emp.json()["hourly_cost_rate"]) == 38.5
        fin_dash_after = client.get("/api/stage56/dashboard", headers=fin_hdr).json()
        assert not any(e["employee_id"] == eid for e in fin_dash_after["pending_actions"]["employee_rates"])

        # Inactive customer blocked on new project
        assert client.patch(f"/api/org/customers/{cid}", headers=fin_hdr, json={"status": "INACTIVE"}).status_code == 200
        assert client.post(
            "/api/org/projects",
            headers=pm_hdr,
            json={"customer_id": cid, "branch_id": 1, "project_code": "PRJ-INACT", "project_name": "Should Fail"},
        ).status_code == 400


def test_cross_project_fk_isolation_unscoped_attachments_approvals_and_rotating_ip_lockout():
    with TestClient(app) as client:
        admin_hdr = {"Authorization": f"Bearer {_login(client, 'admin@actionbuilders.ae', TEST_ADMIN_PASSWORD).json()['access_token']}"}
        pm_a = client.post(
            "/api/org/users",
            headers=admin_hdr,
            json={"email": "pma.cross@actionbuilders.ae", "full_name": "PM A", "password": "Strong@123", "role": "PROJECT_MANAGER"},
        ).json()
        assert client.post(
            "/api/org/users",
            headers=admin_hdr,
            json={"email": "pmb.cross@actionbuilders.ae", "full_name": "PM B", "password": "Strong@123", "role": "PROJECT_MANAGER"},
        ).status_code == 200
        assert client.post(
            "/api/org/users",
            headers=admin_hdr,
            json={"email": "eng.cross@actionbuilders.ae", "full_name": "Eng Cross", "password": "Strong@123", "role": "SITE_ENGINEER"},
        ).status_code == 200
        assert client.post(
            "/api/org/users",
            headers=admin_hdr,
            json={"email": "fin.cross@actionbuilders.ae", "full_name": "Fin Cross", "password": "Strong@123", "role": "FINANCE"},
        ).status_code == 200

        pm_a_hdr = {"Authorization": f"Bearer {_login(client, 'pma.cross@actionbuilders.ae', 'Strong@123').json()['access_token']}"}
        pm_b_hdr = {"Authorization": f"Bearer {_login(client, 'pmb.cross@actionbuilders.ae', 'Strong@123').json()['access_token']}"}
        eng_hdr = {"Authorization": f"Bearer {_login(client, 'eng.cross@actionbuilders.ae', 'Strong@123').json()['access_token']}"}
        fin_hdr = {"Authorization": f"Bearer {_login(client, 'fin.cross@actionbuilders.ae', 'Strong@123').json()['access_token']}"}

        cust = client.post("/api/org/customers", headers=admin_hdr, json={"customer_code": "C-XPRJ-1", "legal_name": "Cross Client"}).json()
        proj_a = client.post(
            "/api/org/projects",
            headers=pm_a_hdr,
            json={"customer_id": cust["customer_id"], "branch_id": 1, "project_code": "XPRJ-A", "project_name": "Project A"},
        ).json()
        proj_b = client.post(
            "/api/org/projects",
            headers=pm_b_hdr,
            json={"customer_id": cust["customer_id"], "branch_id": 1, "project_code": "XPRJ-B", "project_name": "Project B"},
        ).json()
        pa_id, pb_id = proj_a["project_id"], proj_b["project_id"]

        # Create activities & BOQs on A and B so each project generates an ApprovalRequest
        act_a = client.post("/api/stage12/activities", headers=pm_a_hdr, json={"project_id": pa_id, "activity_code": "ACT-A", "name": "Act A"}).json()
        act_b = client.post("/api/stage12/activities", headers=pm_b_hdr, json={"project_id": pb_id, "activity_code": "ACT-B", "name": "Act B"}).json()

        boq_a = client.post(
            "/api/stage12/boqs",
            headers=pm_a_hdr,
            json={
                "project_id": pa_id,
                "revision_no": 1,
                "title": "BOQ A",
                "items": [{"item_no": "1", "cost_type": "LABOUR", "description": "A", "quantity": 1, "uom": "Hrs", "rate": 10, "sell_rate": 15}],
            },
        ).json()
        boq_b = client.post(
            "/api/stage12/boqs",
            headers=pm_b_hdr,
            json={
                "project_id": pb_id,
                "revision_no": 1,
                "title": "BOQ B",
                "items": [{"item_no": "1", "cost_type": "LABOUR", "description": "B", "quantity": 1, "uom": "Hrs", "rate": 10, "sell_rate": 15}],
            },
        ).json()

        # Cross-project parent activity & work order & progress/inspection mismatches must return 400
        assert client.post(
            "/api/stage12/activities",
            headers=pm_a_hdr,
            json={"project_id": pa_id, "parent_activity_id": act_b["activity_id"], "activity_code": "ACT-A2", "name": "Cross Parent"},
        ).status_code == 400
        assert client.post(
            "/api/stage34/work-orders",
            headers=pm_a_hdr,
            json={"project_id": pa_id, "activity_id": act_b["activity_id"], "work_order_no": "WO-X-1", "description": "Cross Act", "planned_qty": 5, "uom": "Hrs"},
        ).status_code == 400

        wo_a = client.post(
            "/api/stage34/work-orders",
            headers=pm_a_hdr,
            json={"project_id": pa_id, "activity_id": act_a["activity_id"], "work_order_no": "WO-A-1", "description": "Valid A", "planned_qty": 5, "uom": "Hrs"},
        ).json()
        wo_b = client.post(
            "/api/stage34/work-orders",
            headers=pm_b_hdr,
            json={"project_id": pb_id, "activity_id": act_b["activity_id"], "work_order_no": "WO-B-1", "description": "Valid B", "planned_qty": 5, "uom": "Hrs"},
        ).json()
        assert client.post(f"/api/stage34/work-orders/{wo_b['work_order_id']}/approve", headers=admin_hdr).status_code == 200
        dp_b = client.post(
            "/api/stage34/daily-progress",
            headers=pm_b_hdr,
            json={"work_order_id": wo_b["work_order_id"], "work_date": "2026-12-01", "output_qty": 1},
        ).json()
        # Cross-WO daily_progress in inspection rejected
        assert client.post(
            "/api/stage34/inspections",
            headers=admin_hdr,
            json={"work_order_id": wo_a["work_order_id"], "progress_id": dp_b["progress_id"], "result": "PASS"},
        ).status_code == 400

        # Governance approvals must filter out Project B approvals for PM A
        pma_approvals = client.get("/api/v1/governance/approvals?limit=200", headers=pm_a_hdr).json()
        pma_boq_ids = {r["entity_id"] for r in pma_approvals["requests"] if r["entity_type"] == "BOQ_REVISION"}
        assert boq_a["boq_revision_id"] in pma_boq_ids
        assert boq_b["boq_revision_id"] not in pma_boq_ids

        # Unscoped attachment (project_id=None) must deny unrelated users
        from pathlib import Path
        from app.config import settings
        from app.database import SessionLocal
        from app.models import Attachment

        up_dir = Path(settings.UPLOAD_DIR)
        up_dir.mkdir(parents=True, exist_ok=True)
        unscoped_file = up_dir / "unscoped_ledger_test.txt"
        unscoped_file.write_text("12345", encoding="utf-8")

        db = SessionLocal()
        try:
            att = Attachment(
                project_id=None,
                entity_type="FINANCE_DOC",
                entity_id=1,
                storage_key="unscoped_ledger_test.txt",
                original_filename="ledger.txt",
                mime_type="text/plain",
                size_bytes=5,
                uploaded_by_id=pm_a["user_id"],
            )
            db.add(att)
            db.commit()
            db.refresh(att)
            unscoped_att_id = att.attachment_id
        finally:
            db.close()

        assert client.get(f"/api/v1/files/{unscoped_att_id}", headers=eng_hdr).status_code == 403
        assert client.get(f"/api/v1/files/{unscoped_att_id}", headers=pm_a_hdr).status_code == 200
        assert client.get(f"/api/v1/files/{unscoped_att_id}", headers=fin_hdr).status_code == 200

        # Invalid clear-pdc status rejected
        pv = client.post(
            "/api/v1/stage56/payments",
            headers=fin_hdr,
            json={"pay_no": "PAY-X-1", "direction": "OUTGOING", "payment_method": "PDC", "pdc_clearance_status": "PENDING", "amount": 100},
        ).json()
        assert client.post(f"/api/v1/stage56/payments/{pv['payment_id']}/clear-pdc?status=INVALID", headers=fin_hdr).status_code == 400
        assert client.post(f"/api/v1/stage56/payments/{pv['payment_id']}/clear-pdc?status=CLEARED", headers=fin_hdr).status_code == 200

        # Distributed / rotating-IP brute-force locks target email bucket across distinct IPs
        from fastapi import HTTPException
        import pytest
        from app.services.auth import check_login_rate_limit, record_login_failure

        db = SessionLocal()
        try:
            for idx in range(15):
                locked = record_login_failure(db, f"203.0.113.{10 + idx}", "pmb.cross@actionbuilders.ae")
                assert locked is (idx == 14)
            with pytest.raises(HTTPException) as exc_info:
                check_login_rate_limit(db, "198.51.100.77", "pmb.cross@actionbuilders.ae")
            assert exc_info.value.status_code == 429
        finally:
            db.close()

        r_dist_locked = _login(client, "pmb.cross@actionbuilders.ae", "Strong@123")
        assert r_dist_locked.status_code == 429

        # Comprehensive 403 checks across /api/* and /api/v1/* for unauthorized project access & audit logs
        for prefix in ("/api", "/api/v1"):
            assert client.get(f"{prefix}/stage12/bundle?project_id={pb_id}", headers=pm_a_hdr).status_code == 403
            assert client.get(f"{prefix}/stage34/bundle?project_id={pb_id}", headers=pm_a_hdr).status_code == 403
            assert client.get(f"{prefix}/stage56/bundle?project_id={pb_id}", headers=pm_a_hdr).status_code == 403
            assert client.get(f"{prefix}/stage56/closures/{pb_id}/scan", headers=pm_a_hdr).status_code == 403
            assert client.post(
                f"{prefix}/stage12/activities",
                headers=pm_a_hdr,
                json={"project_id": pb_id, "activity_code": "ACT-FORBID", "name": "Forbidden"},
            ).status_code == 403
            assert client.post(
                f"{prefix}/stage34/work-orders",
                headers=pm_a_hdr,
                json={"project_id": pb_id, "activity_id": act_b["activity_id"], "work_order_no": "WO-FORBID", "description": "Forbidden", "planned_qty": 1, "uom": "Hrs"},
            ).status_code == 403
            assert client.post(
                f"{prefix}/files/upload",
                headers=pm_a_hdr,
                data={"project_id": str(pb_id), "entity_type": "GRN"},
                files={"file": ("unauth.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image/png")},
            ).status_code == 403
            assert client.get(f"{prefix}/governance/audit-events", headers=pm_a_hdr).status_code == 403
            assert client.get(f"{prefix}/governance/audit-events", headers=fin_hdr).status_code == 200
            assert client.get(f"{prefix}/governance/audit-events", headers=admin_hdr).status_code == 200
