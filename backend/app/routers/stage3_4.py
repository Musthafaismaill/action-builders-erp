from datetime import date, datetime
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Activity,
    Attachment,
    BoqItem,
    BoqRevision,
    Branch,
    DailyProgress,
    Employee,
    EmployeeAssignment,
    Grn,
    GrnItem,
    Inspection,
    Material,
    PurchaseOrder,
    Site,
    StockLedger,
    StorageLocation,
    User,
    Warehouse,
    WorkOrder,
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
    resolve_pending_entity_requests,
    resolve_scoped_project_ids,
)

router = APIRouter(prefix="/stage34", tags=["Stage 3 & 4 - Delivery, Inventory & Execution"])


def _validate_attachment_project(db: Session, ref: str | None, project_id: int) -> None:
    if not ref:
        return
    parsed_path = urlparse(ref.strip()).path
    id_part: str | None = None
    for prefix in ("/api/v1/files/", "/api/files/"):
        if parsed_path.startswith(prefix):
            id_part = parsed_path.removeprefix(prefix).strip("/")
            break
    if id_part is None:
        return
    if not id_part.isdigit():
        raise HTTPException(status_code=400, detail="Invalid attachment reference.")
    att = db.get(Attachment, int(id_part))
    if not att or (att.project_id is not None and att.project_id != project_id):
        raise HTTPException(status_code=400, detail="Attachment does not belong to this project.")


class GrnItemIn(BaseModel):
    material_id: int
    delivered_qty: float
    accepted_qty: float
    rejected_qty: float = 0
    batch_serial_ref: str | None = None
    quarantine_claim_ref: str | None = None


class CreateGrnIn(BaseModel):
    po_id: int
    warehouse_id: int
    grn_no: str
    delivery_note_no: str
    photo_ref: str | None = None
    items: list[GrnItemIn]


class StockTransferIn(BaseModel):
    project_id: int
    material_id: int
    from_location_id: int
    to_location_id: int
    qty: float
    source_doc_ref: str


class StockIssueWorkOrderIn(BaseModel):
    project_id: int
    work_order_id: int
    material_id: int
    from_location_id: int
    qty: float
    source_doc_ref: str


class CreateEmployeeIn(BaseModel):
    branch_id: int
    employee_code: str
    full_name: str
    trade: str
    employment_type: str = "DIRECT_PERMANENT"
    hourly_cost_rate: float | None = None


class UpdateEmployeeIn(BaseModel):
    branch_id: int | None = None
    full_name: str | None = None
    trade: str | None = None
    employment_type: str | None = None
    hourly_cost_rate: float | None = None
    status: str | None = None


class CreateWorkOrderIn(BaseModel):
    project_id: int
    site_id: int | None = None
    activity_id: int
    boq_item_id: int | None = None
    work_order_no: str
    description: str
    planned_qty: float
    uom: str
    measurement_mode: str = "UNIT_RATE"


class CreateAssignmentIn(BaseModel):
    employee_id: int
    project_id: int
    work_order_id: int
    equipment_name: str | None = None
    start_at_utc: datetime
    end_at_utc: datetime
    planned_hours: float


class CreateDailyProgressIn(BaseModel):
    work_order_id: int
    shift_id: str = "DAY_SHIFT"
    work_date: date
    output_qty: float
    labour_hours: float = 0
    labour_cost: float = 0
    equipment_hours: float = 0
    equipment_cost: float = 0
    evidence_ref: str | None = None
    delay_reason: str | None = None


class CreateInspectionIn(BaseModel):
    work_order_id: int
    progress_id: int
    inspection_type: str = "SUPERVISOR_DAILY"
    result: str
    findings: str | None = None


@router.get("/bundle")
def get_stage34_bundle(
    request: Request,
    project_id: int | None = None,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    grn_q = apply_project_filter(select(Grn).order_by(Grn.grn_id.desc()), Grn.project_id, scoped_ids)
    sl_q = apply_project_filter(select(StockLedger).order_by(StockLedger.stock_txn_id.desc()), StockLedger.project_id, scoped_ids)
    wo_q = apply_project_filter(select(WorkOrder).order_by(WorkOrder.work_order_id.desc()), WorkOrder.project_id, scoped_ids)
    emp_q = select(Employee).order_by(Employee.employee_id)
    as_q = apply_project_filter(select(EmployeeAssignment).order_by(EmployeeAssignment.assignment_id.desc()), EmployeeAssignment.project_id, scoped_ids)

    grns = db.execute(grn_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    wos = db.execute(wo_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    dp_q = select(DailyProgress).order_by(DailyProgress.progress_id.desc())
    ins_q = select(Inspection).order_by(Inspection.inspection_id.desc())
    if scoped_ids is not None:
        all_wo_ids = list(
            db.execute(apply_project_filter(select(WorkOrder.work_order_id), WorkOrder.project_id, scoped_ids)).scalars().all()
        )
        dp_q = dp_q.where(DailyProgress.work_order_id.in_(all_wo_ids)) if all_wo_ids else dp_q.where(DailyProgress.work_order_id == -1)
        ins_q = ins_q.where(Inspection.work_order_id.in_(all_wo_ids)) if all_wo_ids else ins_q.where(Inspection.work_order_id == -1)

    payload = {
        "grns": [{**to_json_safe(g), "items": [to_json_safe(i) for i in g.items]} for g in grns],
        "stock_ledger": [to_json_safe(s) for s in db.execute(sl_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "work_orders": [to_json_safe(w) for w in wos],
        "employees": [to_json_safe(e) for e in db.execute(emp_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "assignments": [to_json_safe(a) for a in db.execute(as_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "daily_progress": [to_json_safe(d) for d in db.execute(dp_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "inspections": [to_json_safe(i) for i in db.execute(ins_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
    }
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {
                "grns": count_stmt_rows(db, grn_q),
                "stock_ledger": count_stmt_rows(db, sl_q),
                "work_orders": count_stmt_rows(db, wo_q),
                "employees": count_stmt_rows(db, emp_q),
                "assignments": count_stmt_rows(db, as_q),
                "daily_progress": count_stmt_rows(db, dp_q),
                "inspections": count_stmt_rows(db, ins_q),
            },
        }
    return payload


@router.get("/grns")
def list_grns(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(Grn).order_by(Grn.grn_id.desc()), Grn.project_id, scoped_ids)
    return paginate_select(
        request,
        response,
        db,
        q,
        page,
        serializer=lambda g: {**to_json_safe(g), "items": [to_json_safe(i) for i in g.items]},
    )


def _validate_location_for_project(
    db: Session, location_id: int, project_id: int, label: str
) -> StorageLocation:
    loc = db.get(StorageLocation, location_id)
    if not loc:
        raise HTTPException(status_code=404, detail=f"{label} storage location not found")
    wh = db.get(Warehouse, loc.warehouse_id)
    if not wh or (wh.project_id is not None and wh.project_id != project_id):
        raise HTTPException(status_code=400, detail=f"{label} storage location does not belong to target project")
    return loc


@router.post("/grns")
def post_grn(
    payload: CreateGrnIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "SITE_ENGINEER", "PROJECT_MANAGER")),
):
    po = db.get(PurchaseOrder, payload.po_id)
    if not po or po.status not in ("ISSUED", "PARTIALLY_RECEIVED"):
        raise HTTPException(status_code=400, detail="GRN can only be posted against an ISSUED LPO.")
    ensure_project_editable(db, po.project_id, actor)
    wh = db.get(Warehouse, payload.warehouse_id)
    if not wh:
        raise HTTPException(status_code=404, detail="Target warehouse not found")
    if wh.project_id is not None and wh.project_id != po.project_id:
        raise HTTPException(status_code=400, detail="Target warehouse belongs to a different project")
    _validate_attachment_project(db, payload.photo_ref, po.project_id)
    if not payload.delivery_note_no.strip():
        raise HTTPException(status_code=400, detail="Delivery Note No is mandatory for Stage 3 inspection.")
    for it in payload.items:
        ensure_active_master(db, Material, it.material_id, "Material")

    usable_loc = db.execute(
        select(StorageLocation).where(
            StorageLocation.warehouse_id == payload.warehouse_id,
            StorageLocation.location_type.in_(["PROJECT_ALLOCATED", "USABLE"]),
        )
    ).scalars().first()
    quarantine_loc = db.execute(
        select(StorageLocation).where(StorageLocation.location_type == "QUARANTINE")
    ).scalars().first()
    if not usable_loc:
        raise HTTPException(status_code=400, detail="No usable/project-allocated storage location found in target warehouse.")

    has_rej = any(i.rejected_qty > 0 for i in payload.items)
    has_acc = any(i.accepted_qty > 0 for i in payload.items)
    grn_status = "PARTIAL_QUARANTINE" if (has_rej and has_acc) else ("REJECTED_QUARANTINED" if has_rej else "POSTED")

    grn = Grn(
        po_id=po.po_id,
        warehouse_id=payload.warehouse_id,
        project_id=po.project_id,
        grn_no=payload.grn_no,
        delivery_note_no=payload.delivery_note_no,
        photo_ref=payload.photo_ref,
        status=grn_status,
    )
    for it in payload.items:
        grn.items.append(GrnItem(**it.model_dump()))
        po_rate = next((float(pi.unit_rate_ex_vat) for pi in po.items if pi.material_id == it.material_id), 0.0)
        if it.accepted_qty > 0:
            db.add(StockLedger(
                material_id=it.material_id,
                location_id=usable_loc.location_id,
                project_id=po.project_id,
                qty_delta=it.accepted_qty,
                unit_cost=po_rate,
                txn_type="GRN_RECEIPT",
                source_doc_ref=payload.grn_no,
            ))
        if it.rejected_qty > 0 and quarantine_loc:
            db.add(StockLedger(
                material_id=it.material_id,
                location_id=quarantine_loc.location_id,
                project_id=po.project_id,
                qty_delta=it.rejected_qty,
                unit_cost=po_rate,
                txn_type="QUARANTINE_IN",
                source_doc_ref=payload.grn_no,
            ))

    if has_acc:
        po.status = "RECEIVED"
    db.add(grn)
    db.flush()
    record_audit_event(db, actor.user_id, "POST_GRN", "GRN", grn.grn_id, None, grn)
    db.commit()
    return {**to_json_safe(grn), "items": [to_json_safe(i) for i in grn.items]}


@router.get("/stock-ledger")
def list_stock_ledger(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(StockLedger).order_by(StockLedger.stock_txn_id.desc()), StockLedger.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/stock/transfer")
def transfer_stock(
    payload: StockTransferIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "SITE_ENGINEER", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    ensure_active_master(db, Material, payload.material_id, "Material")
    _validate_location_for_project(db, payload.from_location_id, payload.project_id, "Source")
    _validate_location_for_project(db, payload.to_location_id, payload.project_id, "Destination")
    db.add(StockLedger(material_id=payload.material_id, location_id=payload.from_location_id, project_id=payload.project_id, qty_delta=-abs(payload.qty), txn_type="TRANSFER_DISPATCH", source_doc_ref=payload.source_doc_ref))
    db.add(StockLedger(material_id=payload.material_id, location_id=payload.to_location_id, project_id=payload.project_id, qty_delta=abs(payload.qty), txn_type="TRANSFER_ACCEPT", source_doc_ref=payload.source_doc_ref))
    db.flush()
    record_audit_event(db, actor.user_id, "STOCK_TRANSFER", "STOCK_LEDGER", payload.project_id, None, payload.model_dump())
    db.commit()
    return {"status": "TRANSFER_ACCEPTED", "qty": payload.qty}


@router.post("/grns/{grn_id}/quarantine-resolve")
def resolve_quarantine(
    grn_id: int,
    action: str,
    claim_ref: str,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "SITE_ENGINEER", "QA_QC_INSPECTOR", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    grn = db.get(Grn, grn_id)
    if not grn:
        raise HTTPException(status_code=404, detail="GRN not found")
    ensure_project_editable(db, grn.project_id, actor)
    for it in grn.items:
        if float(it.rejected_qty) > 0:
            it.quarantine_claim_ref = f"{action}:{claim_ref}"
    grn.status = "POSTED" if action == "ACCEPTED_BALANCE" else f"QUARANTINE_{action}"
    record_audit_event(db, actor.user_id, f"QUARANTINE_{action}", "GRN", grn.grn_id, None, {"claim_ref": claim_ref})
    db.commit()
    return {**to_json_safe(grn), "items": [to_json_safe(i) for i in grn.items]}


@router.post("/stock/issue-work-order")
def issue_material_to_work_order(
    payload: StockIssueWorkOrderIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "SITE_ENGINEER", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    ensure_active_master(db, Material, payload.material_id, "Material")
    _validate_location_for_project(db, payload.from_location_id, payload.project_id, "Source")
    wo = db.get(WorkOrder, payload.work_order_id)
    if not wo or wo.project_id != payload.project_id:
        raise HTTPException(status_code=404, detail="Work Order not found for this project")
    if wo.status not in ("APPROVED", "IN_PROGRESS"):
        raise HTTPException(status_code=400, detail="Stage 3 Rule: Materials can only be issued to an APPROVED or IN_PROGRESS Work Order.")

    txn = StockLedger(
        material_id=payload.material_id,
        location_id=payload.from_location_id,
        project_id=payload.project_id,
        work_order_id=wo.work_order_id,
        qty_delta=-abs(payload.qty),
        txn_type="ISSUE_WO",
        source_doc_ref=payload.source_doc_ref,
    )
    db.add(txn)
    db.flush()
    record_audit_event(db, actor.user_id, "ISSUE_TO_WORK_ORDER", "STOCK_LEDGER", txn.stock_txn_id, None, txn)
    db.commit()
    return to_json_safe(txn)


@router.get("/employees")
def list_employees(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Employee).order_by(Employee.employee_id), page)


@router.post("/employees")
def create_employee(
    payload: CreateEmployeeIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "FINANCE")),
):
    code = payload.employee_code.strip().upper()
    ensure_unique_code(db, Employee, Employee.employee_code, code, "Employee")
    ensure_active_master(db, Branch, payload.branch_id, "Branch")

    can_set_rate = actor.role in ("ADMIN", "FINANCE")
    if not can_set_rate and payload.hourly_cost_rate is not None and float(payload.hourly_cost_rate) != 0:
        raise HTTPException(status_code=403, detail="Only Finance or Admin can set employee hourly cost rates.")

    if can_set_rate:
        rate = float(payload.hourly_cost_rate) if payload.hourly_cost_rate is not None else 25.0
        if rate < 0:
            raise HTTPException(status_code=400, detail="Hourly cost rate cannot be negative.")
    else:
        rate = 0.0

    e = Employee(
        branch_id=payload.branch_id,
        employee_code=code,
        full_name=payload.full_name.strip(),
        trade=payload.trade.strip(),
        employment_type=payload.employment_type,
        hourly_cost_rate=rate,
        status="ACTIVE",
    )
    db.add(e)
    db.flush()
    if rate <= 0:
        create_approval_request(db, "EMPLOYEE_RATE", e.employee_id, "RATE_SETUP", "FINANCE_ADMIN_SET_RATE")
        record_audit_event(
            db,
            actor.user_id,
            "CREATE_PENDING_RATE",
            "EMPLOYEE",
            e.employee_id,
            None,
            {**to_json_safe(e), "action_required": "Finance/Admin must set hourly_cost_rate"},
        )
    else:
        record_audit_event(db, actor.user_id, "CREATE", "EMPLOYEE", e.employee_id, None, e)
    db.commit()
    return to_json_safe(e)


@router.patch("/employees/{employee_id}")
def update_employee(
    employee_id: int,
    payload: UpdateEmployeeIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "FINANCE")),
):
    e = db.get(Employee, employee_id)
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    can_set_rate = actor.role in ("ADMIN", "FINANCE")
    if not can_set_rate and payload.hourly_cost_rate is not None:
        raise HTTPException(status_code=403, detail="Only Finance or Admin can edit employee hourly cost rates.")

    before = to_json_safe(e)
    if payload.branch_id is not None:
        ensure_active_master(db, Branch, payload.branch_id, "Branch")
        e.branch_id = payload.branch_id
    if payload.full_name is not None:
        e.full_name = payload.full_name.strip()
    if payload.trade is not None:
        e.trade = payload.trade.strip()
    if payload.employment_type is not None:
        e.employment_type = payload.employment_type
    if payload.status is not None:
        e.status = normalize_master_status(payload.status) or e.status
    if payload.hourly_cost_rate is not None:
        if payload.hourly_cost_rate < 0:
            raise HTTPException(status_code=400, detail="Hourly cost rate cannot be negative.")
        e.hourly_cost_rate = float(payload.hourly_cost_rate)
        if e.hourly_cost_rate > 0:
            resolve_pending_entity_requests(
                db,
                "EMPLOYEE_RATE",
                e.employee_id,
                actor.user_id,
                f"Hourly cost rate set to AED {e.hourly_cost_rate:.2f}.",
            )
    record_audit_event(db, actor.user_id, "UPDATE", "EMPLOYEE", e.employee_id, before, e)
    db.commit()
    return to_json_safe(e)


@router.get("/work-orders")
def list_work_orders(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(WorkOrder).order_by(WorkOrder.work_order_id.desc()), WorkOrder.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/work-orders")
def create_work_order(
    payload: CreateWorkOrderIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_ENGINEER", "ESTIMATOR_QS", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    act = db.get(Activity, payload.activity_id)
    if not act or act.project_id != payload.project_id:
        raise HTTPException(status_code=400, detail="Activity does not belong to target project")
    if payload.site_id is not None:
        site = db.get(Site, payload.site_id)
        if not site or site.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Site does not belong to target project")
    if payload.boq_item_id is not None:
        bi = db.get(BoqItem, payload.boq_item_id)
        rev = db.get(BoqRevision, bi.boq_revision_id) if bi else None
        if not rev or rev.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="BOQ Item does not belong to target project")
    wo = WorkOrder(**payload.model_dump(), created_by_id=actor.user_id, status="DRAFT")
    db.add(wo)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "WORK_ORDER", wo.work_order_id, None, wo)
    db.commit()
    return to_json_safe(wo)


@router.post("/work-orders/{work_order_id}/approve")
def approve_work_order(
    work_order_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work Order not found")
    ensure_project_editable(db, wo.project_id, actor)
    enforce_segregation_of_duties(actor, wo.created_by_id, "Work Order")
    wo.status = "APPROVED"
    record_audit_event(db, actor.user_id, "APPROVE_WORK_ORDER", "WORK_ORDER", wo.work_order_id, None, wo)
    db.commit()
    return to_json_safe(wo)


@router.get("/assignments")
def list_assignments(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(EmployeeAssignment).order_by(EmployeeAssignment.assignment_id.desc()), EmployeeAssignment.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/assignments")
def create_assignment(
    payload: CreateAssignmentIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_ENGINEER", "SITE_SUPERVISOR", "PROJECT_MANAGER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    ensure_active_master(db, Employee, payload.employee_id, "Employee")
    wo = db.get(WorkOrder, payload.work_order_id)
    if not wo or wo.project_id != payload.project_id:
        raise HTTPException(status_code=400, detail="Work Order does not belong to target project")
    if payload.end_at_utc <= payload.start_at_utc:
        raise HTTPException(status_code=400, detail="End timestamp must be after Start timestamp")

    overlap = db.execute(
        select(EmployeeAssignment).where(
            EmployeeAssignment.employee_id == payload.employee_id,
            EmployeeAssignment.status.in_(["PLANNED", "ACTIVE"]),
            EmployeeAssignment.start_at_utc < payload.end_at_utc,
            EmployeeAssignment.end_at_utc > payload.start_at_utc,
        )
    ).scalar_one_or_none()
    if overlap:
        raise HTTPException(status_code=409, detail=f"Assignment overlap detected with assignment #{overlap.assignment_id} on work order #{overlap.work_order_id}")

    assn = EmployeeAssignment(**payload.model_dump(), status="ACTIVE")
    db.add(assn)
    db.flush()
    record_audit_event(db, actor.user_id, "ASSIGN_RESOURCE", "EMPLOYEE_ASSIGNMENT", assn.assignment_id, None, assn)
    db.commit()
    return to_json_safe(assn)


@router.get("/daily-progress")
def list_daily_progress(
    request: Request,
    response: Response,
    work_order_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, None)
    q = select(DailyProgress).join(WorkOrder, WorkOrder.work_order_id == DailyProgress.work_order_id)
    if work_order_id is not None:
        wo = db.get(WorkOrder, work_order_id)
        if not wo:
            raise HTTPException(status_code=404, detail="Work Order not found")
        ensure_project_access(db, user, wo.project_id)
        q = q.where(DailyProgress.work_order_id == work_order_id)
    else:
        q = apply_project_filter(q, WorkOrder.project_id, scoped_ids)
    return paginate_select(request, response, db, q.order_by(DailyProgress.progress_id.desc()), page)


@router.post("/daily-progress")
def submit_daily_progress(
    payload: CreateDailyProgressIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_ENGINEER", "SITE_SUPERVISOR", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    wo = db.get(WorkOrder, payload.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work Order not found")
    ensure_project_editable(db, wo.project_id, actor)
    _validate_attachment_project(db, payload.evidence_ref, wo.project_id)
    if wo.status not in ("APPROVED", "IN_PROGRESS"):
        raise HTTPException(status_code=400, detail="Work Order must be APPROVED before logging Daily Progress.")

    dp = DailyProgress(**payload.model_dump(), submitted_by=actor.user_id, status="SUBMITTED")
    wo.status = "IN_PROGRESS"
    db.add(dp)
    db.flush()
    record_audit_event(db, actor.user_id, "SUBMIT_PROGRESS", "DAILY_PROGRESS", dp.progress_id, None, dp)
    db.commit()
    return to_json_safe(dp)


@router.post("/daily-progress/{progress_id}/resubmit")
def resubmit_daily_progress(
    progress_id: int,
    output_qty: float,
    evidence_ref: str | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_ENGINEER", "SITE_SUPERVISOR", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    dp = db.get(DailyProgress, progress_id)
    if not dp:
        raise HTTPException(status_code=404, detail="Daily Progress not found")
    wo = db.get(WorkOrder, dp.work_order_id)
    ensure_project_editable(db, wo.project_id, actor)
    _validate_attachment_project(db, evidence_ref, wo.project_id)
    dp.output_qty = output_qty
    if evidence_ref:
        dp.evidence_ref = evidence_ref
    dp.status = "SUBMITTED"
    record_audit_event(db, actor.user_id, "RESUBMIT_PROGRESS", "DAILY_PROGRESS", dp.progress_id, None, dp)
    db.commit()
    return to_json_safe(dp)


@router.get("/inspections")
def list_inspections(
    request: Request,
    response: Response,
    work_order_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_ids = resolve_scoped_project_ids(db, user, None)
    q = select(Inspection).join(WorkOrder, WorkOrder.work_order_id == Inspection.work_order_id)
    if work_order_id is not None:
        wo = db.get(WorkOrder, work_order_id)
        if not wo:
            raise HTTPException(status_code=404, detail="Work Order not found")
        ensure_project_access(db, user, wo.project_id)
        q = q.where(Inspection.work_order_id == work_order_id)
    else:
        q = apply_project_filter(q, WorkOrder.project_id, scoped_ids)
    return paginate_select(request, response, db, q.order_by(Inspection.inspection_id.desc()), page)


@router.post("/inspections")
def record_inspection(
    payload: CreateInspectionIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("SITE_SUPERVISOR", "QA_QC_INSPECTOR", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    wo = db.get(WorkOrder, payload.work_order_id)
    dp = db.get(DailyProgress, payload.progress_id)
    if not wo or not dp:
        raise HTTPException(status_code=404, detail="Work Order or Daily Progress not found")
    if dp.work_order_id != wo.work_order_id:
        raise HTTPException(status_code=400, detail="Daily Progress entry does not belong to Work Order")
    ensure_project_editable(db, wo.project_id, actor)

    insp = Inspection(**payload.model_dump(), inspector_id=actor.user_id)
    db.add(insp)
    db.flush()

    if payload.result == "ACCEPTED":
        dp.status = "APPROVED"
        db.flush()
        approved_total = sum(
            float(x.output_qty)
            for x in db.execute(
                select(DailyProgress).where(DailyProgress.work_order_id == wo.work_order_id, DailyProgress.status == "APPROVED")
            ).scalars().all()
        )
        wo.accepted_qty = round(approved_total, 3)
        if float(wo.accepted_qty) >= float(wo.planned_qty):
            wo.status = "COMPLETED"
    elif payload.result == "NCR_REWORK":
        dp.status = "NCR_REWORK"
    elif payload.result == "STANDBY":
        dp.status = "STANDBY"
        wo.status = "STANDBY"

    record_audit_event(db, actor.user_id, f"INSPECT_{payload.result}", "INSPECTION", insp.inspection_id, None, insp)
    db.commit()
    return to_json_safe(insp)
