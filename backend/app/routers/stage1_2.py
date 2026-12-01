from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Activity,
    BoqItem,
    BoqRevision,
    Material,
    MaterialRequirement,
    Project,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    StockLedger,
    StorageLocation,
    Supplier,
    SupplierQuote,
    User,
    Warehouse,
)
from app.services.audit import record_audit_event, to_json_safe
from app.services.auth import get_current_user, require_roles
from app.services.pagination import (
    BundleLimitParams,
    PaginationParams,
    count_stmt_rows,
    is_v1_request,
    paginate_select,
)
from app.services.workflow import (
    apply_project_filter,
    create_approval_request,
    enforce_segregation_of_duties,
    ensure_active_master,
    ensure_project_access,
    ensure_project_editable,
    ensure_unique_code,
    normalize_master_status,
    record_approval_decision,
    resolve_pending_entity_requests,
    resolve_scoped_project_ids,
)

router = APIRouter(prefix="/stage12", tags=["Stage 1 & 2 - Baseline & Sourcing"])


class CreateActivityRequest(BaseModel):
    project_id: int
    parent_activity_id: int | None = None
    activity_code: str
    name: str
    start_date: date | None = None
    end_date: date | None = None
    depends_on_activity_id: int | None = None


class BoqItemIn(BaseModel):
    activity_id: int | None = None
    material_id: int | None = None
    item_no: str
    cost_type: str = "MATERIAL"
    description: str
    quantity: float
    uom: str
    rate: float
    sell_rate: float = 0
    wastage_pct: float = 0
    cost_code: str = "CC-MAT"


class CreateBoqRequest(BaseModel):
    project_id: int
    revision_no: int = 1
    title: str = "Baseline Rev 1"
    items: list[BoqItemIn]


class ApprovalDecisionIn(BaseModel):
    decision: str
    comments: str | None = None


class CreateMaterialIn(BaseModel):
    item_code: str
    description: str
    base_uom: str
    tracking_type: str = "STANDARD"
    tolerance_policy_pct: float | None = None
    wastage_norm_pct: float | None = None
    standard_rate: float | None = None


class UpdateMaterialIn(BaseModel):
    description: str | None = None
    base_uom: str | None = None
    tracking_type: str | None = None
    tolerance_policy_pct: float | None = None
    wastage_norm_pct: float | None = None
    standard_rate: float | None = None
    status: str | None = None


class CreateSupplierIn(BaseModel):
    supplier_code: str
    legal_name: str
    trn_status: str | None = None
    payment_terms: str | None = None
    is_subcontractor: bool = False


class UpdateSupplierIn(BaseModel):
    legal_name: str | None = None
    trn_status: str | None = None
    payment_terms: str | None = None
    approval_status: str | None = None
    is_subcontractor: bool | None = None


class CreateQuoteIn(BaseModel):
    pr_id: int
    supplier_id: int
    unit_rate_ex_vat: float
    freight_landed_cost: float = 0
    lead_time_days: int = 3


class CreateLpoIn(BaseModel):
    supplier_id: int
    project_id: int
    pr_id: int | None = None
    po_no: str
    items: list[dict]


def _apply_boq_items(db: Session, rev: BoqRevision, items: list[BoqItemIn]):
    """Populates BoqRevision items and calculates material/labour/equipment/subcontract totals."""
    mat = lab = eqp = sub = sell = 0.0
    rev.items.clear()
    for it in items:
        if it.material_id:
            ensure_active_master(db, Material, it.material_id, "Material")
        if it.activity_id:
            act = db.get(Activity, it.activity_id)
            if not act or act.project_id != rev.project_id:
                raise HTTPException(status_code=400, detail="BOQ item activity does not belong to target project")
        amt = it.quantity * it.rate
        samt = it.quantity * it.sell_rate
        if it.cost_type == "MATERIAL":
            mat += amt
        elif it.cost_type == "LABOUR":
            lab += amt
        elif it.cost_type == "EQUIPMENT":
            eqp += amt
        elif it.cost_type == "SUBCONTRACT":
            sub += amt
        sell += samt
        rev.items.append(BoqItem(**it.model_dump()))
    rev.materials_estimate = round(mat, 2)
    rev.labour_estimate = round(lab, 2)
    rev.equipment_estimate = round(eqp, 2)
    rev.subcontract_estimate = round(sub, 2)
    rev.total_cost_estimate = round(mat + lab + eqp + sub, 2)
    rev.total_sell_value = round(sell, 2)


def _compute_supply_for_material(db: Session, project_id: int, material_id: int, net_qty: float, wastage_pct: float):
    req_qty = round(net_qty * (1.0 + wastage_pct / 100.0), 3)

    loc_rows = db.execute(
        select(
            StorageLocation.location_id,
            StorageLocation.location_type,
            Warehouse.warehouse_id,
            Warehouse.project_id,
            func.coalesce(func.sum(StockLedger.qty_delta), 0),
        )
        .join(Warehouse, Warehouse.warehouse_id == StorageLocation.warehouse_id)
        .outerjoin(StockLedger, (StockLedger.location_id == StorageLocation.location_id) & (StockLedger.material_id == material_id))
        .where(StorageLocation.location_type != "QUARANTINE")
        .group_by(StorageLocation.location_id, StorageLocation.location_type, Warehouse.warehouse_id, Warehouse.project_id)
    ).all()

    total_on_hand = 0.0
    project_stock = 0.0
    surplus_wh_id = None
    surplus_qty = 0.0

    for _loc_id, _loc_type, wh_id, wh_proj_id, qty_sum in loc_rows:
        q = max(0.0, float(qty_sum or 0))
        total_on_hand += q
        if wh_proj_id == project_id:
            project_stock += q
        elif q > surplus_qty:
            surplus_qty = q
            surplus_wh_id = wh_id

    reserved = float(
        db.execute(
            select(func.coalesce(func.sum(MaterialRequirement.required_qty), 0)).where(
                MaterialRequirement.material_id == material_id,
                MaterialRequirement.reservation_status == "RESERVED",
            )
        ).scalar_one()
        or 0
    )

    inbound = float(
        db.execute(
            select(func.coalesce(func.sum(PurchaseOrderItem.quantity), 0))
            .join(PurchaseOrder, PurchaseOrder.po_id == PurchaseOrderItem.po_id)
            .where(
                PurchaseOrderItem.material_id == material_id,
                PurchaseOrder.project_id == project_id,
                PurchaseOrder.status.in_(["ISSUED", "PARTIALLY_RECEIVED"]),
            )
        ).scalar_one()
        or 0
    )

    shortage = max(0.0, round(req_qty - project_stock - inbound, 3))
    return {
        "required_qty": req_qty,
        "on_hand_qty": round(total_on_hand, 3),
        "reserved_qty": round(reserved, 3),
        "project_stock_qty": round(project_stock, 3),
        "inbound_qty": round(inbound, 3),
        "shortage_qty": shortage,
        "surplus_warehouse_id": surplus_wh_id if surplus_qty > 0 else None,
    }


@router.get("/bundle")
def get_stage12_bundle(
    request: Request,
    project_id: int | None = None,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    mat_q = select(Material).order_by(Material.material_id)
    sup_q = select(Supplier).order_by(Supplier.supplier_id)
    act_q = apply_project_filter(select(Activity).order_by(Activity.activity_id), Activity.project_id, scoped_ids)
    boq_q = apply_project_filter(select(BoqRevision).order_by(BoqRevision.boq_revision_id.desc()), BoqRevision.project_id, scoped_ids)
    req_q = apply_project_filter(select(MaterialRequirement).order_by(MaterialRequirement.requirement_id.desc()), MaterialRequirement.project_id, scoped_ids)
    pr_q = apply_project_filter(select(PurchaseRequisition).order_by(PurchaseRequisition.pr_id.desc()), PurchaseRequisition.project_id, scoped_ids)
    po_q = apply_project_filter(select(PurchaseOrder).order_by(PurchaseOrder.po_id.desc()), PurchaseOrder.project_id, scoped_ids)

    revs = db.execute(boq_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    prs = db.execute(pr_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    pos = db.execute(po_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    q_stmt = select(SupplierQuote).order_by(SupplierQuote.vat_excl_landed_total.asc())
    if scoped_ids is not None:
        all_pr_ids = list(
            db.execute(apply_project_filter(select(PurchaseRequisition.pr_id), PurchaseRequisition.project_id, scoped_ids)).scalars().all()
        )
        q_stmt = q_stmt.where(SupplierQuote.pr_id.in_(all_pr_ids)) if all_pr_ids else q_stmt.where(SupplierQuote.pr_id == -1)

    payload = {
        "materials": [to_json_safe(m) for m in db.execute(mat_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "suppliers": [to_json_safe(s) for s in db.execute(sup_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "activities": [to_json_safe(a) for a in db.execute(act_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "boqs": [{**to_json_safe(r), "items": [to_json_safe(i) for i in r.items]} for r in revs],
        "requirements": [to_json_safe(r) for r in db.execute(req_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "prs": [{**to_json_safe(p), "items": [to_json_safe(i) for i in p.items]} for p in prs],
        "quotes": [to_json_safe(q) for q in db.execute(q_stmt.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "lpos": [{**to_json_safe(p), "items": [to_json_safe(i) for i in p.items]} for p in pos],
    }
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {
                "materials": count_stmt_rows(db, mat_q),
                "suppliers": count_stmt_rows(db, sup_q),
                "activities": count_stmt_rows(db, act_q),
                "boqs": count_stmt_rows(db, boq_q),
                "requirements": count_stmt_rows(db, req_q),
                "prs": count_stmt_rows(db, pr_q),
                "quotes": count_stmt_rows(db, q_stmt),
                "lpos": count_stmt_rows(db, po_q),
            },
        }
    return payload


@router.get("/activities")
def list_activities(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(Activity).order_by(Activity.activity_id), Activity.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/activities")
def create_activity(
    payload: CreateActivityRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    if payload.parent_activity_id is not None:
        parent = db.get(Activity, payload.parent_activity_id)
        if not parent or parent.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Parent activity does not belong to target project")
    if payload.depends_on_activity_id is not None:
        dep = db.get(Activity, payload.depends_on_activity_id)
        if not dep or dep.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Dependency activity does not belong to target project")
    act = Activity(**payload.model_dump())
    db.add(act)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "ACTIVITY", act.activity_id, None, act)
    db.commit()
    return to_json_safe(act)


@router.get("/boqs")
def list_boqs(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(BoqRevision).order_by(BoqRevision.boq_revision_id.desc()), BoqRevision.project_id, scoped_ids)
    return paginate_select(
        request,
        response,
        db,
        q,
        page,
        serializer=lambda r: {**to_json_safe(r), "items": [to_json_safe(i) for i in r.items]},
    )


@router.post("/boqs")
def create_boq(
    payload: CreateBoqRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    rev = BoqRevision(
        project_id=payload.project_id,
        revision_no=payload.revision_no,
        title=payload.title,
        status="PENDING_APPROVAL",
        created_by_id=actor.user_id,
    )
    _apply_boq_items(db, rev, payload.items)
    db.add(rev)
    db.flush()
    create_approval_request(db, "BOQ_REVISION", rev.boq_revision_id, "BASELINE_APPROVAL", "PM_APPROVAL")
    record_audit_event(db, actor.user_id, "CREATE", "BOQ_REVISION", rev.boq_revision_id, None, rev)
    db.commit()
    return {**to_json_safe(rev), "items": [to_json_safe(i) for i in rev.items]}


@router.put("/boqs/{boq_revision_id}")
def revise_boq(
    boq_revision_id: int,
    payload: CreateBoqRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    rev = db.get(BoqRevision, boq_revision_id)
    if not rev:
        raise HTTPException(status_code=404, detail="BOQ Revision not found")
    if rev.status == "APPROVED":
        raise HTTPException(status_code=400, detail="Approved BOQ Baseline cannot be edited directly. Create a new revision.")
    ensure_project_editable(db, rev.project_id, actor)
    before = to_json_safe(rev)
    rev.title = payload.title
    rev.created_by_id = actor.user_id
    rev.status = "PENDING_APPROVAL"
    _apply_boq_items(db, rev, payload.items)
    create_approval_request(db, "BOQ_REVISION", rev.boq_revision_id, "BASELINE_APPROVAL", "PM_APPROVAL")
    record_audit_event(db, actor.user_id, "REVISE_RESUBMIT", "BOQ_REVISION", rev.boq_revision_id, before, rev)
    db.commit()
    return {**to_json_safe(rev), "items": [to_json_safe(i) for i in rev.items]}


@router.post("/boqs/{boq_revision_id}/decision")
def decide_boq(
    boq_revision_id: int,
    payload: ApprovalDecisionIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    rev = db.get(BoqRevision, boq_revision_id)
    if not rev:
        raise HTTPException(status_code=404, detail="BOQ Revision not found")
    ensure_project_editable(db, rev.project_id, actor)
    if payload.decision == "APPROVED":
        enforce_segregation_of_duties(actor, rev.created_by_id, "BOQ Revision")
    before = to_json_safe(rev)

    if payload.decision == "APPROVED":
        rev.status = "APPROVED"
        rev.approved_at = datetime.utcnow()
        rev.approved_by_id = actor.user_id
        proj = db.get(Project, rev.project_id)
        proj.baseline_approved = True
        proj.status = "ACTIVE"
        if float(proj.contract_value) == 0 and float(rev.total_sell_value) > 0:
            proj.contract_value = rev.total_sell_value
    else:
        rev.status = "REVISION_REQUIRED"

    record_approval_decision(db, "BOQ_REVISION", rev.boq_revision_id, actor.user_id, payload.decision, payload.comments)
    record_audit_event(db, actor.user_id, f"BASELINE_{payload.decision}", "BOQ_REVISION", rev.boq_revision_id, before, rev)
    db.commit()
    return to_json_safe(rev)


@router.get("/materials")
def list_materials(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Material).order_by(Material.material_id), page)


@router.post("/materials")
def create_material(
    payload: CreateMaterialIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "ESTIMATOR_QS", "STOREKEEPER", "FINANCE")),
):
    code = payload.item_code.strip().upper()
    ensure_unique_code(db, Material, Material.item_code, code, "Material")
    can_price = actor.role in ("ADMIN", "FINANCE", "ESTIMATOR_QS")
    if not can_price and (
        (payload.standard_rate is not None and float(payload.standard_rate) != 0)
        or payload.tolerance_policy_pct is not None
        or payload.wastage_norm_pct is not None
    ):
        raise HTTPException(status_code=403, detail="Only Estimator/QS, Finance, or Admin can set material standard rates or norms.")

    rate = float(payload.standard_rate) if (can_price and payload.standard_rate is not None) else 0.0
    tol = float(payload.tolerance_policy_pct) if (can_price and payload.tolerance_policy_pct is not None) else 2.0
    waste = float(payload.wastage_norm_pct) if (can_price and payload.wastage_norm_pct is not None) else 3.0
    if rate < 0 or tol < 0 or waste < 0:
        raise HTTPException(status_code=400, detail="Material rate, tolerance, and wastage cannot be negative.")

    m = Material(
        item_code=code,
        description=payload.description.strip(),
        base_uom=payload.base_uom.strip(),
        tracking_type=payload.tracking_type,
        tolerance_policy_pct=tol,
        wastage_norm_pct=waste,
        standard_rate=rate,
        status="ACTIVE",
    )
    db.add(m)
    db.flush()
    if rate <= 0:
        create_approval_request(db, "MATERIAL_RATE", m.material_id, "MATERIAL_PRICING", "QS_FINANCE_ADMIN_RATE")
    record_audit_event(db, actor.user_id, "CREATE", "MATERIAL", m.material_id, None, m)
    db.commit()
    return to_json_safe(m)


@router.patch("/materials/{material_id}")
def update_material(
    material_id: int,
    payload: UpdateMaterialIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "ESTIMATOR_QS", "STOREKEEPER", "FINANCE")),
):
    m = db.get(Material, material_id)
    if not m:
        raise HTTPException(status_code=404, detail="Material not found")
    can_price = actor.role in ("ADMIN", "FINANCE", "ESTIMATOR_QS")
    if not can_price and any(x is not None for x in (payload.standard_rate, payload.tolerance_policy_pct, payload.wastage_norm_pct)):
        raise HTTPException(status_code=403, detail="Only Estimator/QS, Finance, or Admin can edit material standard rates or norms.")

    before = to_json_safe(m)
    if payload.description is not None:
        m.description = payload.description.strip()
    if payload.base_uom is not None:
        m.base_uom = payload.base_uom.strip()
    if payload.tracking_type is not None:
        m.tracking_type = payload.tracking_type
    if payload.status is not None:
        m.status = normalize_master_status(payload.status) or m.status
    if payload.standard_rate is not None:
        if payload.standard_rate < 0:
            raise HTTPException(status_code=400, detail="Standard rate cannot be negative.")
        m.standard_rate = float(payload.standard_rate)
    if payload.tolerance_policy_pct is not None:
        if payload.tolerance_policy_pct < 0:
            raise HTTPException(status_code=400, detail="Tolerance percentage cannot be negative.")
        m.tolerance_policy_pct = float(payload.tolerance_policy_pct)
    if payload.wastage_norm_pct is not None:
        if payload.wastage_norm_pct < 0:
            raise HTTPException(status_code=400, detail="Wastage norm percentage cannot be negative.")
        m.wastage_norm_pct = float(payload.wastage_norm_pct)
    if float(m.standard_rate) > 0:
        resolve_pending_entity_requests(db, "MATERIAL_RATE", m.material_id, actor.user_id, f"Standard rate set to AED {float(m.standard_rate):.2f}.")
    record_audit_event(db, actor.user_id, "UPDATE", "MATERIAL", m.material_id, before, m)
    db.commit()
    return to_json_safe(m)


@router.post("/boqs/{boq_revision_id}/generate-demand")
def generate_material_demand(
    boq_revision_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROCUREMENT_OFFICER", "PROJECT_MANAGER")),
):
    rev = db.get(BoqRevision, boq_revision_id)
    if not rev or rev.status != "APPROVED":
        raise HTTPException(status_code=400, detail="BOQ Revision must be APPROVED before time-phasing material demand.")
    ensure_project_editable(db, rev.project_id, actor)

    created = []
    for item in rev.items:
        if item.cost_type == "MATERIAL" and item.material_id:
            exists = db.execute(
                select(MaterialRequirement).where(MaterialRequirement.boq_item_id == item.boq_item_id)
            ).scalar_one_or_none()
            if exists:
                continue
            mat = db.get(Material, item.material_id)
            wastage = float(item.wastage_pct or (mat.wastage_norm_pct if mat else 0))
            supply = _compute_supply_for_material(db, rev.project_id, item.material_id, float(item.quantity), wastage)
            act = db.get(Activity, item.activity_id) if item.activity_id else None
            req_date = act.start_date if act and act.start_date else date.today()
            mr = MaterialRequirement(
                project_id=rev.project_id,
                activity_id=item.activity_id,
                boq_item_id=item.boq_item_id,
                material_id=item.material_id,
                net_qty=item.quantity,
                wastage_pct=wastage,
                required_date=req_date,
                **supply,
            )
            db.add(mr)
            db.flush()
            created.append(to_json_safe(mr))
    record_audit_event(db, actor.user_id, "GENERATE_DEMAND", "BOQ_REVISION", rev.boq_revision_id, None, {"created": len(created)})
    db.commit()
    return {"created": created, "count": len(created)}


@router.get("/requirements")
def list_requirements(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(MaterialRequirement).order_by(MaterialRequirement.requirement_id.desc()), MaterialRequirement.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/requirements/{requirement_id}/reserve")
def reserve_stock(
    requirement_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "PROCUREMENT_OFFICER", "PROJECT_MANAGER")),
):
    mr = db.get(MaterialRequirement, requirement_id)
    if not mr:
        raise HTTPException(status_code=404, detail="Requirement not found")
    ensure_project_editable(db, mr.project_id, actor)
    if float(mr.shortage_qty) > 0:
        raise HTTPException(status_code=400, detail="Shortage exists — transfer surplus or raise PR instead.")
    mr.reservation_status = "RESERVED"
    record_audit_event(db, actor.user_id, "RESERVE_STOCK", "MATERIAL_REQUIREMENT", mr.requirement_id, None, mr)
    db.commit()
    return to_json_safe(mr)


@router.post("/requirements/{requirement_id}/raise-pr")
def raise_pr_from_requirement(
    requirement_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_ENGINEER", "ESTIMATOR_QS", "PROCUREMENT_OFFICER", "PROJECT_MANAGER")),
):
    mr = db.get(MaterialRequirement, requirement_id)
    if not mr:
        raise HTTPException(status_code=404, detail="Requirement not found")
    ensure_project_editable(db, mr.project_id, actor)
    qty = float(mr.shortage_qty) if float(mr.shortage_qty) > 0 else float(mr.required_qty)
    mat = db.get(Material, mr.material_id)
    pr_no = f"PR-{mr.project_id}-{mr.requirement_id}-{int(datetime.utcnow().timestamp()) % 10000}"
    pr = PurchaseRequisition(
        project_id=mr.project_id,
        requirement_id=mr.requirement_id,
        requested_by=actor.user_id,
        pr_no=pr_no,
        required_date=mr.required_date,
        status="PENDING_APPROVAL",
        items=[PurchaseRequisitionItem(material_id=mr.material_id, quantity=qty, uom=mat.base_uom)],
    )
    db.add(pr)
    db.flush()
    mr.reservation_status = "PR_RAISED"
    create_approval_request(db, "PURCHASE_REQUISITION", pr.pr_id, "PR_APPROVAL", "PM_APPROVAL")
    record_audit_event(db, actor.user_id, "RAISE_PR", "PURCHASE_REQUISITION", pr.pr_id, None, pr)
    db.commit()
    return {**to_json_safe(pr), "items": [to_json_safe(i) for i in pr.items]}


@router.get("/prs")
def list_prs(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(PurchaseRequisition).order_by(PurchaseRequisition.pr_id.desc()), PurchaseRequisition.project_id, scoped_ids)
    return paginate_select(
        request,
        response,
        db,
        q,
        page,
        serializer=lambda p: {**to_json_safe(p), "items": [to_json_safe(i) for i in p.items]},
    )


@router.post("/prs/{pr_id}/decision")
def decide_pr(
    pr_id: int,
    payload: ApprovalDecisionIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    pr = db.get(PurchaseRequisition, pr_id)
    if not pr:
        raise HTTPException(status_code=404, detail="PR not found")
    ensure_project_editable(db, pr.project_id, actor)
    if payload.decision == "APPROVED":
        enforce_segregation_of_duties(actor, pr.requested_by, "Purchase Requisition")
    pr.status = "APPROVED" if payload.decision == "APPROVED" else "REJECTED"
    record_approval_decision(db, "PURCHASE_REQUISITION", pr.pr_id, actor.user_id, payload.decision, payload.comments)
    record_audit_event(db, actor.user_id, f"PR_{payload.decision}", "PURCHASE_REQUISITION", pr.pr_id, None, pr)
    db.commit()
    return to_json_safe(pr)


_SUPPLIER_TRN_STATUSES = {"PENDING", "VERIFIED", "REJECTED"}
_SUPPLIER_APPROVAL_STATUSES = {"APPROVED", "PENDING_FINANCE", "INACTIVE"}


@router.get("/suppliers")
def list_suppliers(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Supplier).order_by(Supplier.supplier_id), page)


@router.post("/suppliers")
def create_supplier(
    payload: CreateSupplierIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "FINANCE")),
):
    code = payload.supplier_code.strip().upper()
    ensure_unique_code(db, Supplier, Supplier.supplier_code, code, "Supplier")
    can_verify = actor.role in ("ADMIN", "FINANCE")
    req_trn = payload.trn_status.strip().upper() if payload.trn_status else None
    req_terms = payload.payment_terms.strip() if payload.payment_terms else None
    if not can_verify and (
        (req_trn is not None and req_trn != "PENDING")
        or (req_terms is not None and req_terms != "Pending Finance Review")
    ):
        raise HTTPException(status_code=403, detail="Only Finance or Admin can verify supplier TRN status or set payment terms.")

    if can_verify:
        trn_status = req_trn or "VERIFIED"
        if trn_status not in _SUPPLIER_TRN_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid supplier trn_status. Allowed: PENDING, VERIFIED, REJECTED.")
        payment_terms = req_terms or "Net 30 Days"
        approval_status = "APPROVED" if trn_status == "VERIFIED" else ("INACTIVE" if trn_status == "REJECTED" else "PENDING_FINANCE")
    else:
        trn_status = "PENDING"
        payment_terms = "Pending Finance Review"
        approval_status = "PENDING_FINANCE"

    s = Supplier(
        supplier_code=code,
        legal_name=payload.legal_name.strip(),
        trn_status=trn_status,
        payment_terms=payment_terms,
        approval_status=approval_status,
        is_subcontractor=payload.is_subcontractor,
    )
    db.add(s)
    db.flush()
    if trn_status == "PENDING":
        create_approval_request(db, "SUPPLIER_FINANCE", s.supplier_id, "SUPPLIER_VERIFICATION", "FINANCE_ADMIN_VERIFY")
    record_audit_event(db, actor.user_id, "CREATE", "SUPPLIER", s.supplier_id, None, s)
    db.commit()
    return to_json_safe(s)


@router.patch("/suppliers/{supplier_id}")
def update_supplier(
    supplier_id: int,
    payload: UpdateSupplierIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "FINANCE")),
):
    s = db.get(Supplier, supplier_id)
    if not s:
        raise HTTPException(status_code=404, detail="Supplier not found")
    can_verify = actor.role in ("ADMIN", "FINANCE")
    if not can_verify and (payload.trn_status is not None or payload.payment_terms is not None):
        raise HTTPException(status_code=403, detail="Only Finance or Admin can verify supplier TRN status or update payment terms.")
    if not can_verify and payload.approval_status == "APPROVED" and s.trn_status != "VERIFIED":
        raise HTTPException(status_code=403, detail="Supplier cannot be marked APPROVED before Finance verifies TRN status.")

    before = to_json_safe(s)
    if payload.legal_name is not None:
        s.legal_name = payload.legal_name.strip()
    if payload.is_subcontractor is not None:
        s.is_subcontractor = payload.is_subcontractor
    if payload.trn_status is not None:
        trn_norm = payload.trn_status.strip().upper()
        if trn_norm not in _SUPPLIER_TRN_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid supplier trn_status. Allowed: PENDING, VERIFIED, REJECTED.")
        s.trn_status = trn_norm
        if trn_norm == "VERIFIED" and payload.approval_status is None and s.approval_status == "PENDING_FINANCE":
            s.approval_status = "APPROVED"
        elif trn_norm == "REJECTED" and payload.approval_status is None:
            s.approval_status = "INACTIVE"
    if payload.payment_terms is not None:
        s.payment_terms = payload.payment_terms.strip() or "Net 30 Days"
    if payload.approval_status is not None:
        app_norm = payload.approval_status.strip().upper()
        if app_norm not in _SUPPLIER_APPROVAL_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid supplier approval_status. Allowed: APPROVED, PENDING_FINANCE, INACTIVE.")
        s.approval_status = app_norm
    if s.trn_status == "VERIFIED":
        resolve_pending_entity_requests(db, "SUPPLIER_FINANCE", s.supplier_id, actor.user_id, "Supplier TRN & payment terms verified by Finance/Admin.")
    record_audit_event(db, actor.user_id, "UPDATE", "SUPPLIER", s.supplier_id, before, s)
    db.commit()
    return to_json_safe(s)


@router.get("/quotes")
def list_quotes(
    request: Request,
    response: Response,
    pr_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, None)
    q = select(SupplierQuote).join(PurchaseRequisition, PurchaseRequisition.pr_id == SupplierQuote.pr_id)
    if pr_id is not None:
        pr = db.get(PurchaseRequisition, pr_id)
        if not pr:
            raise HTTPException(status_code=404, detail="PR not found")
        ensure_project_access(db, user, pr.project_id)
        q = q.where(SupplierQuote.pr_id == pr_id)
    else:
        q = apply_project_filter(q, PurchaseRequisition.project_id, scoped_ids)
    return paginate_select(request, response, db, q.order_by(SupplierQuote.vat_excl_landed_total.asc()), page)


@router.post("/quotes")
def create_quote(
    payload: CreateQuoteIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    pr = db.get(PurchaseRequisition, payload.pr_id)
    if not pr:
        raise HTTPException(status_code=404, detail="PR not found")
    ensure_project_editable(db, pr.project_id, actor)
    ensure_active_master(db, Supplier, payload.supplier_id, "Supplier", status_attr="approval_status")
    qty = sum(float(i.quantity) for i in pr.items)
    landed = round(qty * payload.unit_rate_ex_vat + payload.freight_landed_cost, 2)
    q = SupplierQuote(
        pr_id=payload.pr_id,
        supplier_id=payload.supplier_id,
        unit_rate_ex_vat=payload.unit_rate_ex_vat,
        freight_landed_cost=payload.freight_landed_cost,
        vat_excl_landed_total=landed,
        lead_time_days=payload.lead_time_days,
    )
    db.add(q)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "SUPPLIER_QUOTE", q.quote_id, None, q)
    db.commit()
    return to_json_safe(q)


@router.post("/quotes/{quote_id}/select")
def select_winning_quote(
    quote_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    quote = db.get(SupplierQuote, quote_id)
    if not quote:
        raise HTTPException(status_code=404, detail="Quote not found")
    pr = db.get(PurchaseRequisition, quote.pr_id)
    if pr:
        ensure_project_editable(db, pr.project_id, actor)
    siblings = db.execute(select(SupplierQuote).where(SupplierQuote.pr_id == quote.pr_id)).scalars().all()
    for s in siblings:
        s.is_selected = s.quote_id == quote.quote_id
    record_audit_event(db, actor.user_id, "SELECT_QUOTE", "SUPPLIER_QUOTE", quote.quote_id, None, quote)
    db.commit()
    return to_json_safe(quote)


@router.get("/lpos")
def list_lpos(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(PurchaseOrder).order_by(PurchaseOrder.po_id.desc()), PurchaseOrder.project_id, scoped_ids)
    return paginate_select(
        request,
        response,
        db,
        q,
        page,
        serializer=lambda p: {**to_json_safe(p), "items": [to_json_safe(i) for i in p.items]},
    )


@router.post("/lpos")
def create_lpo(
    payload: CreateLpoIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROCUREMENT_OFFICER", "ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    sup = ensure_active_master(db, Supplier, payload.supplier_id, "Supplier", status_attr="approval_status")
    if sup.trn_status == "REJECTED":
        raise HTTPException(status_code=400, detail=f"Supplier '{sup.legal_name}' has REJECTED TRN status.")
    pr: PurchaseRequisition | None = None
    if payload.pr_id is not None:
        pr = db.get(PurchaseRequisition, payload.pr_id)
        if not pr or pr.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Purchase Requisition does not belong to target project")
    sub = 0.0
    po = PurchaseOrder(
        supplier_id=payload.supplier_id,
        project_id=payload.project_id,
        pr_id=payload.pr_id,
        po_no=payload.po_no,
        created_by_id=actor.user_id,
        status="PENDING_APPROVAL",
    )
    for it in payload.items:
        if it.get("material_id"):
            ensure_active_master(db, Material, int(it["material_id"]), "Material")
        line_tot = round(float(it["quantity"]) * float(it["unit_rate_ex_vat"]), 2)
        sub += line_tot
        po.items.append(
            PurchaseOrderItem(
                material_id=it["material_id"],
                quantity=it["quantity"],
                uom=it["uom"],
                unit_rate_ex_vat=it["unit_rate_ex_vat"],
                line_total_ex_vat=line_tot,
            )
        )
    po.subtotal_ex_vat = round(sub, 2)
    po.vat_amount = round(sub * 0.05, 2)
    po.total_amount = round(sub + po.vat_amount, 2)
    db.add(po)
    db.flush()
    if pr is not None:
        pr.status = "ORDERED"
    create_approval_request(db, "PURCHASE_ORDER", po.po_id, "LPO_APPROVAL", "MANAGEMENT_APPROVAL")
    record_audit_event(db, actor.user_id, "CREATE_LPO", "PURCHASE_ORDER", po.po_id, None, po)
    db.commit()
    return {**to_json_safe(po), "items": [to_json_safe(i) for i in po.items]}


@router.post("/lpos/{po_id}/decision")
def decide_lpo(
    po_id: int,
    payload: ApprovalDecisionIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    po = db.get(PurchaseOrder, po_id)
    if not po:
        raise HTTPException(status_code=404, detail="LPO not found")
    ensure_project_editable(db, po.project_id, actor)
    if payload.decision == "APPROVED":
        enforce_segregation_of_duties(actor, po.created_by_id, "LPO")
        po.status = "ISSUED"
        po.acknowledged_at = datetime.utcnow()
    else:
        po.status = "REJECTED"
    record_approval_decision(db, "PURCHASE_ORDER", po.po_id, actor.user_id, payload.decision, payload.comments)
    record_audit_event(db, actor.user_id, f"LPO_{payload.decision}", "PURCHASE_ORDER", po.po_id, None, po)
    db.commit()
    return to_json_safe(po)
