from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Activity,
    BoqItem,
    BoqRevision,
    Branch,
    Company,
    Customer,
    Employee,
    Material,
    Project,
    ProjectMember,
    Site,
    StorageLocation,
    Supplier,
    User,
    Warehouse,
)
from app.services.auth import hash_password


def bootstrap_production_org(db: Session):
    """Idempotently provision only the core Company, HQ Branch, central stores, and initial Admin login."""
    comp = db.execute(select(Company)).scalars().first()
    if not comp:
        comp = Company(
            company_code="ABC",
            legal_name="Action Builders Construction LLC",
            currency_code=settings.DEFAULT_CURRENCY,
            trn="100555888999003",
            status="ACTIVE",
        )
        db.add(comp)
        db.flush()

    branch = db.execute(select(Branch)).scalars().first()
    if not branch:
        branch = Branch(company_id=comp.company_id, branch_code="HQ-DXB", name="Head Office - Dubai", status="ACTIVE")
        db.add(branch)
        db.flush()

    if not db.execute(select(Warehouse)).scalars().first():
        central_wh = Warehouse(
            branch_id=branch.branch_id,
            warehouse_code="WH-CENTRAL",
            name="Central Material Yard - Al Quoz",
            warehouse_type="MAIN_YARD",
        )
        quar_wh = Warehouse(
            branch_id=branch.branch_id,
            warehouse_code="WH-QUAR",
            name="Central Quarantine & Rejected Store",
            warehouse_type="QUARANTINE",
        )
        db.add_all([central_wh, quar_wh])
        db.flush()
        db.add(StorageLocation(warehouse_id=central_wh.warehouse_id, location_code="LOC-CENTRAL-USABLE", location_type="USABLE"))
        db.add(StorageLocation(warehouse_id=quar_wh.warehouse_id, location_code="LOC-QUAR-MAIN", location_type="QUARANTINE"))

    if not db.execute(select(User)).scalars().first():
        admin = User(
            email=settings.INITIAL_ADMIN_EMAIL.strip().lower(),
            full_name=settings.INITIAL_ADMIN_NAME,
            password_hash=hash_password(settings.INITIAL_ADMIN_PASSWORD),
            role="ADMIN",
            branch_id=branch.branch_id,
            token_version=1,
        )
        db.add(admin)

    db.commit()


def seed_demo_data(db: Session):
    """Optional sample project & role accounts seeded ONLY when SEED_DEMO_DATA=true."""
    if db.execute(select(Project)).scalars().first():
        return

    branch = db.execute(select(Branch)).scalars().first()
    if not branch:
        bootstrap_production_org(db)
        branch = db.execute(select(Branch)).scalars().first()

    demo_users = [
        ("pm@actionbuilders.ae", "Tariq Al Mansoor (PM)", "Pm@12345", "PROJECT_MANAGER"),
        ("qs@actionbuilders.ae", "Sara Al Hashimi (QS)", "Qs@12345", "ESTIMATOR_QS"),
        ("site@actionbuilders.ae", "Omar Hassan (Site Eng)", "Site@123", "SITE_ENGINEER"),
        ("supervisor@actionbuilders.ae", "Bilal Khan (Supervisor)", "Sup@1234", "SITE_SUPERVISOR"),
        ("finance@actionbuilders.ae", "Nadia Patel (Finance)", "Fin@1234", "FINANCE"),
    ]
    created_users: dict[str, User] = {}
    for email, name, pwd, role in demo_users:
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if existing:
            created_users[role] = existing
        else:
            u = User(email=email, full_name=name, password_hash=hash_password(pwd), role=role, branch_id=branch.branch_id)
            db.add(u)
            db.flush()
            created_users[role] = u

    cust = Customer(
        customer_code="CUST-001",
        legal_name="Emaar Oasis Development LLC",
        trn="100222333444003",
        billing_terms="30 Days from IPC Certification",
    )
    db.add(cust)
    db.flush()

    sup_mat = Supplier(
        supplier_code="SUP-MAT-01",
        legal_name="Emirates Steel & Cement Trading",
        trn_status="VERIFIED",
        payment_terms="Net 30 Days",
        is_subcontractor=False,
    )
    sup_sub = Supplier(
        supplier_code="SUP-SUB-01",
        legal_name="Al Noor MEP Contracting LLC",
        trn_status="VERIFIED",
        payment_terms="IPC Back-to-Back",
        is_subcontractor=True,
    )
    db.add_all([sup_mat, sup_sub])
    db.flush()

    mats = [
        Material(item_code="MAT-STL-16", description="Deformed Steel Rebar 16mm", base_uom="Kg", tracking_type="BATCH", tolerance_policy_pct=2.0, wastage_norm_pct=5.0, standard_rate=3.1),
        Material(item_code="MAT-CON-C40", description="Ready-Mix Concrete C40", base_uom="m3", tracking_type="STANDARD", tolerance_policy_pct=2.0, wastage_norm_pct=3.0, standard_rate=265.0),
        Material(item_code="MAT-BLK-200", description="Hollow Concrete Blocks 200mm", base_uom="Nos", tracking_type="STANDARD", tolerance_policy_pct=3.0, wastage_norm_pct=4.0, standard_rate=4.5),
    ]
    db.add_all(mats)
    db.flush()

    emps = [
        Employee(branch_id=branch.branch_id, employee_code="EMP-001", full_name="Rashid Ali", trade="Steel Fixer", employment_type="DIRECT_PERMANENT", hourly_cost_rate=28.0),
        Employee(branch_id=branch.branch_id, employee_code="EMP-002", full_name="Imran Sheikh", trade="Mason", employment_type="DIRECT_PERMANENT", hourly_cost_rate=26.0),
        Employee(branch_id=branch.branch_id, employee_code="EMP-003", full_name="Faisal Noor", trade="Heavy Equipment Operator", employment_type="DIRECT_CONTRACT", hourly_cost_rate=42.0),
    ]
    db.add_all(emps)

    proj = Project(
        customer_id=cust.customer_id,
        branch_id=branch.branch_id,
        project_code="PRJ-2026-01",
        project_name="Al Barsha Villa Cluster (Phase 1)",
        project_manager_id=created_users["PROJECT_MANAGER"].user_id,
        start_date=date(2026, 11, 1),
        end_date=date(2027, 8, 30),
        contract_value=2450000.0,
        retention_pct=10.0,
        advance_pct=10.0,
        baseline_approved=True,
        status="ACTIVE",
    )
    db.add(proj)
    db.flush()

    for role_key in ("PROJECT_MANAGER", "ESTIMATOR_QS", "SITE_ENGINEER", "SITE_SUPERVISOR"):
        u = created_users[role_key]
        db.add(ProjectMember(project_id=proj.project_id, user_id=u.user_id, project_role=u.role))

    site_wh = Warehouse(
        branch_id=branch.branch_id,
        project_id=proj.project_id,
        warehouse_code="WH-PRJ-01",
        name="Site Store - Al Barsha Villa",
        warehouse_type="SITE_STORE",
    )
    db.add(site_wh)
    db.flush()
    db.add(StorageLocation(warehouse_id=site_wh.warehouse_id, location_code="LOC-PRJ01-ALLOC", location_type="PROJECT_ALLOCATED"))

    db.add(Site(project_id=proj.project_id, site_code="SITE-AB-01", name="Plot 44 - Al Barsha South", address="Al Barsha South 2, Dubai, UAE"))

    act1 = Activity(project_id=proj.project_id, activity_code="WBS-1.1", name="Excavation & Substructure", start_date=date(2026, 11, 5), end_date=date(2026, 12, 20))
    act2 = Activity(project_id=proj.project_id, activity_code="WBS-1.2", name="Superstructure & Masonry", start_date=date(2026, 12, 21), end_date=date(2027, 3, 15))
    db.add_all([act1, act2])
    db.flush()

    boq = BoqRevision(
        project_id=proj.project_id,
        revision_no=1,
        title="Contract Baseline Rev 1",
        materials_estimate=775000.0,
        labour_estimate=420000.0,
        equipment_estimate=180000.0,
        subcontract_estimate=625000.0,
        total_cost_estimate=2000000.0,
        total_sell_value=2450000.0,
        status="APPROVED",
        created_by_id=created_users["ESTIMATOR_QS"].user_id,
        approved_by_id=created_users["PROJECT_MANAGER"].user_id,
        items=[
            BoqItem(activity_id=act1.activity_id, material_id=mats[0].material_id, item_no="1.1.1", cost_type="MATERIAL", description="16mm Steel Rebar Supply", quantity=25000, uom="Kg", rate=3.1, sell_rate=4.2, wastage_pct=5.0, cost_code="CC-MAT"),
            BoqItem(activity_id=act1.activity_id, material_id=mats[1].material_id, item_no="1.1.2", cost_type="MATERIAL", description="C40 Structural Concrete", quantity=1200, uom="m3", rate=265.0, sell_rate=340.0, wastage_pct=3.0, cost_code="CC-MAT"),
            BoqItem(activity_id=act2.activity_id, item_no="1.2.1", cost_type="SUBCONTRACT", description="MEP First & Second Fix Package", quantity=1, uom="Lump Sum", rate=625000.0, sell_rate=780000.0, wastage_pct=0, cost_code="CC-SUB"),
        ],
    )
    db.add(boq)
    db.commit()


def seed_initial_data(db: Session):
    bootstrap_production_org(db)
    if settings.SEED_DEMO_DATA:
        seed_demo_data(db)
