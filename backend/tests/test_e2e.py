from datetime import datetime
from fastapi.testclient import TestClient
from app.main import app
from tests.conftest import TEST_ADMIN_PASSWORD


def test_full_6_stage_construction_workflow():
    with TestClient(app) as client:
        # Login as Admin
        r = client.post("/api/org/login", json={"email": "admin@actionbuilders.ae", "password": TEST_ADMIN_PASSWORD})
        assert r.status_code == 200, r.text
        token = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Stage 1: Create Project, Site, WBS Activity, BOQ & Approve Baseline
        custs = client.get("/api/org/customers", headers=headers).json()
        branches = client.get("/api/org/branches", headers=headers).json()
        mats = client.get("/api/stage12/materials", headers=headers).json()
        sups = client.get("/api/stage12/suppliers", headers=headers).json()

        suffix = str(int(datetime.utcnow().timestamp()))[-5:]
        p_res = client.post("/api/org/projects", headers=headers, json={
            "customer_id": custs[0]["customer_id"],
            "branch_id": branches[0]["branch_id"],
            "project_code": f"TPRJ-{suffix}",
            "project_name": f"Test Tower {suffix}",
            "contract_value": 500000,
            "retention_pct": 10,
            "advance_pct": 10,
        })
        assert p_res.status_code == 200, p_res.text
        proj = p_res.json()
        pid = proj["project_id"]

        act = client.post("/api/stage12/activities", headers=headers, json={
            "project_id": pid,
            "activity_code": "WBS-T1",
            "name": "Foundation Works",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
        }).json()

        boq = client.post("/api/stage12/boqs", headers=headers, json={
            "project_id": pid,
            "revision_no": 1,
            "title": "Test Baseline",
            "items": [
                {
                    "activity_id": act["activity_id"],
                    "material_id": mats[0]["material_id"],
                    "item_no": "1.1",
                    "cost_type": "MATERIAL",
                    "description": "Steel Rebar",
                    "quantity": 1000,
                    "uom": "Kg",
                    "rate": 3.0,
                    "sell_rate": 4.0,
                    "wastage_pct": 5.0,
                }
            ],
        }).json()
        assert client.post(f"/api/stage12/boqs/{boq['boq_revision_id']}/decision", headers=headers, json={"decision": "APPROVED"}).status_code == 200

        # 2. Stage 2: Generate Demand -> Raise PR -> Approve PR -> Quote -> LPO -> Approve LPO
        dem = client.post(f"/api/stage12/boqs/{boq['boq_revision_id']}/generate-demand", headers=headers).json()
        assert dem["count"] == 1
        req = dem["created"][0]
        assert req["required_qty"] == 1050.0

        pr = client.post(f"/api/stage12/requirements/{req['requirement_id']}/raise-pr", headers=headers).json()
        assert client.post(f"/api/stage12/prs/{pr['pr_id']}/decision", headers=headers, json={"decision": "APPROVED"}).status_code == 200

        quote = client.post("/api/stage12/quotes", headers=headers, json={
            "pr_id": pr["pr_id"],
            "supplier_id": sups[0]["supplier_id"],
            "unit_rate_ex_vat": 2.9,
            "freight_landed_cost": 150,
        }).json()
        assert quote["vat_excl_landed_total"] == round(1050 * 2.9 + 150, 2)

        lpo = client.post("/api/stage12/lpos", headers=headers, json={
            "supplier_id": sups[0]["supplier_id"],
            "project_id": pid,
            "pr_id": pr["pr_id"],
            "po_no": f"LPO-{suffix}",
            "items": [{"material_id": mats[0]["material_id"], "quantity": 1050, "uom": "Kg", "unit_rate_ex_vat": 2.9}],
        }).json()
        assert client.post(f"/api/stage12/lpos/{lpo['po_id']}/decision", headers=headers, json={"decision": "APPROVED"}).status_code == 200

        # 3. Stage 3: GRN + Quarantine & Controlled Stock Issue
        wh_data = client.get("/api/org/warehouses", headers=headers).json()
        proj_wh = next(w for w in wh_data["warehouses"] if w["project_id"] == pid)
        proj_loc = next(l for l in wh_data["locations"] if l["warehouse_id"] == proj_wh["warehouse_id"] and l["location_type"] == "PROJECT_ALLOCATED")

        grn = client.post("/api/stage34/grns", headers=headers, json={
            "po_id": lpo["po_id"],
            "warehouse_id": proj_wh["warehouse_id"],
            "grn_no": f"GRN-{suffix}",
            "delivery_note_no": f"DN-{suffix}",
            "items": [{"material_id": mats[0]["material_id"], "delivered_qty": 1050, "accepted_qty": 1000, "rejected_qty": 50}],
        }).json()
        assert grn["status"] == "PARTIAL_QUARANTINE"

        # 4. Stage 4: Work Order, Overlap Check, Stock Issue Guard, Daily Progress & Inspection
        wo = client.post("/api/stage34/work-orders", headers=headers, json={
            "project_id": pid,
            "activity_id": act["activity_id"],
            "work_order_no": f"WO-{suffix}",
            "description": "Rebar Fixing",
            "planned_qty": 1000,
            "uom": "Kg",
        }).json()

        # Issue to unapproved WO must fail
        bad_issue = client.post("/api/stage34/stock/issue-work-order", headers=headers, json={
            "project_id": pid,
            "work_order_id": wo["work_order_id"],
            "material_id": mats[0]["material_id"],
            "from_location_id": proj_loc["location_id"],
            "qty": 200,
            "source_doc_ref": f"ISS-{suffix}",
        })
        assert bad_issue.status_code == 400

        assert client.post(f"/api/stage34/work-orders/{wo['work_order_id']}/approve", headers=headers).status_code == 200
        assert client.post("/api/stage34/stock/issue-work-order", headers=headers, json={
            "project_id": pid,
            "work_order_id": wo["work_order_id"],
            "material_id": mats[0]["material_id"],
            "from_location_id": proj_loc["location_id"],
            "qty": 200,
            "source_doc_ref": f"ISS-{suffix}",
        }).status_code == 200

        emp = client.post("/api/stage34/employees", headers=headers, json={
            "branch_id": branches[0]["branch_id"],
            "employee_code": f"TEMP-{suffix}",
            "full_name": f"Test Worker {suffix}",
            "trade": "Steel Fixer",
            "hourly_cost_rate": 30.0,
        }).json()
        assert client.post("/api/stage34/assignments", headers=headers, json={
            "employee_id": emp["employee_id"],
            "project_id": pid,
            "work_order_id": wo["work_order_id"],
            "start_at_utc": "2026-12-01T08:00:00",
            "end_at_utc": "2026-12-01T17:00:00",
            "planned_hours": 8,
        }).status_code == 200
        overlap = client.post("/api/stage34/assignments", headers=headers, json={
            "employee_id": emp["employee_id"],
            "project_id": pid,
            "work_order_id": wo["work_order_id"],
            "start_at_utc": "2026-12-01T12:00:00",
            "end_at_utc": "2026-12-01T18:00:00",
            "planned_hours": 6,
        })
        assert overlap.status_code == 409

        dp = client.post("/api/stage34/daily-progress", headers=headers, json={
            "work_order_id": wo["work_order_id"],
            "work_date": "2026-12-01",
            "output_qty": 1000,
            "labour_hours": 16,
            "labour_cost": 450,
        }).json()
        assert client.post("/api/stage34/inspections", headers=headers, json={
            "work_order_id": wo["work_order_id"],
            "progress_id": dp["progress_id"],
            "result": "ACCEPTED",
        }).status_code == 200

        # 5. Stage 5: Reconciliation, 3-Way Match, Client IPC Query/Certify, Payment
        rec = client.post("/api/stage56/reconciliations", headers=headers, json={
            "project_id": pid,
            "work_order_id": wo["work_order_id"],
            "material_id": mats[0]["material_id"],
            "issued_qty": 200,
            "consumed_qty": 180,
            "waste_qty": 5,
        }).json()
        assert rec["unexplained_variance"] is True
        assert rec["status"] == "PENDING_INVESTIGATION"
        assert client.post(f"/api/stage56/reconciliations/{rec['reconciliation_id']}/approve-variance?notes=Verified+scrap", headers=headers).status_code == 200

        bad_inv = client.post("/api/stage56/supplier-invoices", headers=headers, json={
            "supplier_id": sups[0]["supplier_id"],
            "po_id": lpo["po_id"],
            "invoice_no": f"PINV-BAD-{suffix}",
            "invoice_date": "2026-12-02",
            "subtotal_ex_vat": 2900,
            "is_stock_invoice": True,
        })
        assert bad_inv.status_code == 400
        assert client.post("/api/stage56/supplier-invoices", headers=headers, json={
            "supplier_id": sups[0]["supplier_id"],
            "po_id": lpo["po_id"],
            "grn_id": grn["grn_id"],
            "invoice_no": f"PINV-{suffix}",
            "invoice_date": "2026-12-02",
            "subtotal_ex_vat": 2900,
            "is_stock_invoice": True,
        }).status_code == 200

        ipc = client.post("/api/stage56/client-ipcs", headers=headers, json={
            "project_id": pid,
            "ipc_no": f"IPC-{suffix}",
            "valuation_date": "2026-12-05",
            "gross_claim": 100000,
            "advance_recovery": 10000,
        }).json()
        assert ipc["certified_value"] == 80000.0
        assert client.post(f"/api/stage56/client-ipcs/{ipc['ipc_id']}/decision", headers=headers, json={"decision": "QUERY_REJECTED", "query_reason": "Check qty"}).status_code == 200
        assert client.post(f"/api/stage56/client-ipcs/{ipc['ipc_id']}/resubmit?gross_claim=100000", headers=headers).status_code == 200
        assert client.post(f"/api/stage56/client-ipcs/{ipc['ipc_id']}/decision", headers=headers, json={"decision": "CERTIFIED"}).status_code == 200

        # 6. Stage 6: Closure & Read-Only Lock
        scan = client.get(f"/api/stage56/closures/{pid}/scan", headers=headers).json()
        assert not scan["has_exceptions"], f"Unexpected open exceptions: {scan}"
        close_res = client.post("/api/stage56/closures", headers=headers, json={
            "project_id": pid,
            "closure_date": "2026-12-30",
            "quality_cleared": True,
            "stock_reconciled": True,
            "open_po_closed": True,
            "final_accounts_settled": True,
            "timesheets_approved": True,
            "equipment_demobilized": True,
            "handover_signed": True,
            "mandatory_exceptions_resolved": True,
        })
        assert close_res.status_code == 200, close_res.text

        # Closed project blocks new activities
        blocked = client.post("/api/stage12/activities", headers=headers, json={
            "project_id": pid,
            "activity_code": "WBS-LOCKED",
            "name": "Should Fail",
        })
        assert blocked.status_code == 409

        # Dashboard & Audit check
        dash = client.get("/api/stage56/dashboard", headers=headers).json()
        assert dash["summary"]["total_projects"] >= 1
        audits = client.get("/api/governance/audit-events?limit=20", headers=headers).json()
        assert len(audits) >= 5
