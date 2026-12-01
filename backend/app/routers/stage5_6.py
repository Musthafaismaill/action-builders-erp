from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ApprovalRequest,
    BoqRevision,
    ClientIpc,
    Customer,
    DailyProgress,
    Employee,
    Grn,
    Material,
    MaterialReconciliation,
    PaymentVoucher,
    Project,
    ProjectClosure,
    PurchaseOrder,
    StockLedger,
    Subcontract,
    SubcontractCertificate,
    Supplier,
    SupplierInvoice,
    User,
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
    ensure_active_master,
    ensure_project_access,
    ensure_project_editable,
    record_approval_decision,
    resolve_scoped_project_ids,
)

router = APIRouter(prefix="/stage56", tags=["Stage 5 & 6 - Cost Control, Finance & Closure"])

FINANCE_VIEW_ROLES = ("ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "FINANCE")


class MaterialReconIn(BaseModel):
    project_id: int
    work_order_id: int | None = None
    material_id: int
    issued_qty: float
    consumed_qty: float
    returned_qty: float = 0
    waste_qty: float = 0
    damage_qty: float = 0


class CreateSubcontractIn(BaseModel):
    project_id: int
    supplier_id: int
    contract_no: str
    scope_description: str
    contract_value: float
    retention_pct: float = 10.0
    advance_terms: str | None = None


class CreateSubcontractCertIn(BaseModel):
    subcontract_id: int
    certificate_no: str
    gross_value: float
    deductions: float = 0


class CreateSupplierInvoiceIn(BaseModel):
    supplier_id: int
    po_id: int | None = None
    grn_id: int | None = None
    certificate_id: int | None = None
    invoice_no: str
    invoice_date: date
    subtotal_ex_vat: float
    is_stock_invoice: bool = True


class CreateClientIpcIn(BaseModel):
    project_id: int
    ipc_no: str
    valuation_date: date
    gross_claim: float
    advance_recovery: float = 0


class IpcDecisionIn(BaseModel):
    decision: str
    query_reason: str | None = None


class CreatePaymentIn(BaseModel):
    supplier_id: int | None = None
    invoice_id: int | None = None
    ipc_id: int | None = None
    pay_no: str
    direction: str = "OUTGOING"
    payment_method: str = "BANK_TRANSFER"
    pdc_clearance_status: str = "CLEARED"
    amount: float


class ProjectClosureIn(BaseModel):
    project_id: int
    closure_date: date
    quality_cleared: bool
    stock_reconciled: bool
    open_po_closed: bool
    final_accounts_settled: bool
    timesheets_approved: bool
    equipment_demobilized: bool
    handover_signed: bool
    mandatory_exceptions_resolved: bool = False
    waiver_reason: str | None = None


def _scoped_invoice_query(db: Session, scoped_ids: set[int] | None):
    q = select(SupplierInvoice).order_by(SupplierInvoice.invoice_id.desc())
    if scoped_ids is None:
        return q
    if not scoped_ids:
        return q.where(SupplierInvoice.invoice_id == -1)
    po_ids = db.execute(select(PurchaseOrder.po_id).where(PurchaseOrder.project_id.in_(scoped_ids))).scalars().all()
    grn_ids = db.execute(select(Grn.grn_id).where(Grn.project_id.in_(scoped_ids))).scalars().all()
    cert_ids = db.execute(
        select(SubcontractCertificate.certificate_id)
        .join(Subcontract, Subcontract.subcontract_id == SubcontractCertificate.subcontract_id)
        .where(Subcontract.project_id.in_(scoped_ids))
    ).scalars().all()
    clauses = []
    if po_ids:
        clauses.append(SupplierInvoice.po_id.in_(po_ids))
    if grn_ids:
        clauses.append(SupplierInvoice.grn_id.in_(grn_ids))
    if cert_ids:
        clauses.append(SupplierInvoice.certificate_id.in_(cert_ids))
    if not clauses:
        return q.where(SupplierInvoice.invoice_id == -1)
    return q.where(or_(*clauses))


def _scoped_payment_query(db: Session, scoped_ids: set[int] | None, scoped_inv_ids: list[int], scoped_ipc_ids: list[int]):
    q = select(PaymentVoucher).order_by(PaymentVoucher.payment_id.desc())
    if scoped_ids is None:
        return q
    clauses = []
    if scoped_inv_ids:
        clauses.append(PaymentVoucher.invoice_id.in_(scoped_inv_ids))
    if scoped_ipc_ids:
        clauses.append(PaymentVoucher.ipc_id.in_(scoped_ipc_ids))
    if not clauses:
        return q.where(PaymentVoucher.payment_id == -1)
    return q.where(or_(*clauses))


@router.get("/reconciliations")
def list_reconciliations(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES, "STOREKEEPER", "SITE_ENGINEER")),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(MaterialReconciliation).order_by(MaterialReconciliation.reconciliation_id.desc()), MaterialReconciliation.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/reconciliations")
def create_reconciliation(
    payload: MaterialReconIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "SITE_ENGINEER", "ESTIMATOR_QS", "PROJECT_MANAGER", "FINANCE", "MANAGEMENT_APPROVER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    mat = ensure_active_master(db, Material, payload.material_id, "Material")
    if payload.work_order_id is not None:
        wo = db.get(WorkOrder, payload.work_order_id)
        if not wo or wo.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Work Order does not belong to target project")

    accounted = payload.consumed_qty + payload.returned_qty + payload.waste_qty + payload.damage_qty
    variance_qty = round(payload.issued_qty - accounted, 3)
    tol_qty = abs(payload.issued_qty) * (float(mat.tolerance_policy_pct) / 100.0)
    unexplained = abs(variance_qty) > tol_qty and abs(variance_qty) > 0.0001
    variance_val = round(variance_qty * float(mat.standard_rate), 2)

    rec = MaterialReconciliation(
        **payload.model_dump(),
        variance_qty=variance_qty,
        variance_value=variance_val,
        unexplained_variance=unexplained,
        status="PENDING_INVESTIGATION" if unexplained else "POSTED",
        posted_at=None if unexplained else datetime.utcnow(),
    )
    db.add(rec)
    db.flush()
    if unexplained:
        create_approval_request(db, "MATERIAL_RECONCILIATION", rec.reconciliation_id, "VARIANCE_INVESTIGATION", "PM_VARIANCE_APPROVAL")
    record_audit_event(db, actor.user_id, "CREATE_RECONCILIATION", "MATERIAL_RECONCILIATION", rec.reconciliation_id, None, rec)
    db.commit()
    return to_json_safe(rec)


@router.post("/reconciliations/{reconciliation_id}/approve-variance")
def approve_variance(
    reconciliation_id: int,
    notes: str,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    rec = db.get(MaterialReconciliation, reconciliation_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Reconciliation not found")
    ensure_project_editable(db, rec.project_id, actor)
    rec.investigation_notes = notes
    rec.approved_by_id = actor.user_id
    rec.status = "POSTED"
    rec.posted_at = datetime.utcnow()
    record_approval_decision(db, "MATERIAL_RECONCILIATION", rec.reconciliation_id, actor.user_id, "APPROVED", notes)
    record_audit_event(db, actor.user_id, "APPROVE_VARIANCE", "MATERIAL_RECONCILIATION", rec.reconciliation_id, None, rec)
    db.commit()
    return to_json_safe(rec)


@router.get("/subcontracts")
def list_subcontracts(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(Subcontract).order_by(Subcontract.subcontract_id.desc()), Subcontract.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/subcontracts")
def create_subcontract(
    payload: CreateSubcontractIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROJECT_MANAGER", "FINANCE", "MANAGEMENT_APPROVER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    ensure_active_master(db, Supplier, payload.supplier_id, "Supplier", status_attr="approval_status")
    sc = Subcontract(**payload.model_dump(), status="ACTIVE")
    db.add(sc)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "SUBCONTRACT", sc.subcontract_id, None, sc)
    db.commit()
    return to_json_safe(sc)


@router.get("/subcontract-certificates")
def list_subcontract_certs(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = select(SubcontractCertificate).join(Subcontract, Subcontract.subcontract_id == SubcontractCertificate.subcontract_id)
    q = apply_project_filter(q, Subcontract.project_id, scoped_ids)
    return paginate_select(request, response, db, q.order_by(SubcontractCertificate.certificate_id.desc()), page)


@router.post("/subcontract-certificates")
def create_subcontract_cert(
    payload: CreateSubcontractCertIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "PROJECT_MANAGER", "FINANCE", "MANAGEMENT_APPROVER")),
):
    sc = db.get(Subcontract, payload.subcontract_id)
    if not sc:
        raise HTTPException(status_code=404, detail="Subcontract not found")
    ensure_project_editable(db, sc.project_id, actor)

    ret = round(payload.gross_value * float(sc.retention_pct) / 100.0, 2)
    net = round(max(0.0, payload.gross_value - ret - payload.deductions), 2)
    cert = SubcontractCertificate(
        subcontract_id=sc.subcontract_id,
        certificate_no=payload.certificate_no,
        gross_value=payload.gross_value,
        retention=ret,
        deductions=payload.deductions,
        net_value=net,
        status="CERTIFIED",
    )
    db.add(cert)
    db.flush()
    record_audit_event(db, actor.user_id, "CERTIFY_SUBCONTRACT", "SUBCONTRACT_CERTIFICATE", cert.certificate_id, None, cert)
    db.commit()
    return to_json_safe(cert)


@router.get("/supplier-invoices")
def list_supplier_invoices(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = _scoped_invoice_query(db, scoped_ids)
    return paginate_select(request, response, db, q, page)


_VALID_PDC_STATUSES = {"PENDING", "CLEARED", "BOUNCED"}


def _resolve_invoice_project_id(db: Session, inv: SupplierInvoice) -> int | None:
    if inv.po_id:
        po = db.get(PurchaseOrder, inv.po_id)
        if po:
            return po.project_id
    if inv.grn_id:
        grn = db.get(Grn, inv.grn_id)
        if grn:
            return grn.project_id
    if inv.certificate_id:
        cert = db.get(SubcontractCertificate, inv.certificate_id)
        if cert:
            sc = db.get(Subcontract, cert.subcontract_id)
            if sc:
                return sc.project_id
    return None


@router.post("/supplier-invoices")
def create_supplier_invoice(
    payload: CreateSupplierInvoiceIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("FINANCE", "PROCUREMENT_OFFICER", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    ensure_active_master(db, Supplier, payload.supplier_id, "Supplier", status_attr="approval_status")
    if payload.is_stock_invoice:
        if not payload.po_id or not payload.grn_id:
            raise HTTPException(
                status_code=400,
                detail="3-Way Match Failed: Stock/material supplier invoice requires both LPO (po_id) and accepted GRN (grn_id).",
            )
        po = db.get(PurchaseOrder, payload.po_id)
        grn = db.get(Grn, payload.grn_id)
        if not po or not grn or grn.po_id != po.po_id or grn.status == "REJECTED_QUARANTINED":
            raise HTTPException(status_code=400, detail="3-Way Match Failed: GRN must belong to the LPO and have accepted stock.")
        if po.supplier_id != payload.supplier_id:
            raise HTTPException(status_code=400, detail="3-Way Match Failed: LPO supplier does not match invoice supplier.")
        ensure_project_editable(db, po.project_id, actor)
    else:
        if not payload.po_id and not payload.certificate_id:
            raise HTTPException(
                status_code=400,
                detail="Non-stock supplier invoice must reference a Purchase Order (po_id) or Subcontract Certificate (certificate_id).",
            )
        if payload.po_id:
            po = db.get(PurchaseOrder, payload.po_id)
            if not po:
                raise HTTPException(status_code=404, detail="Purchase Order not found")
            if po.supplier_id != payload.supplier_id:
                raise HTTPException(status_code=400, detail="Purchase Order supplier does not match invoice supplier.")
            ensure_project_editable(db, po.project_id, actor)
        if payload.certificate_id:
            cert = db.get(SubcontractCertificate, payload.certificate_id)
            sc = db.get(Subcontract, cert.subcontract_id) if cert else None
            if not cert or not sc:
                raise HTTPException(status_code=404, detail="Subcontract Certificate not found")
            if sc.supplier_id != payload.supplier_id:
                raise HTTPException(status_code=400, detail="Subcontract supplier does not match invoice supplier.")
            ensure_project_editable(db, sc.project_id, actor)

    vat = round(payload.subtotal_ex_vat * 0.05, 2)
    tot = round(payload.subtotal_ex_vat + vat, 2)
    inv = SupplierInvoice(
        supplier_id=payload.supplier_id,
        po_id=payload.po_id,
        grn_id=payload.grn_id,
        certificate_id=payload.certificate_id,
        invoice_no=payload.invoice_no,
        invoice_date=payload.invoice_date,
        subtotal_ex_vat=payload.subtotal_ex_vat,
        vat_amount=vat,
        total_amount=tot,
        three_way_match_status="MATCHED" if payload.is_stock_invoice else "SUBCONTRACT_CERT_MATCHED",
        status="APPROVED",
    )
    db.add(inv)
    db.flush()
    record_audit_event(db, actor.user_id, "POST_SUPPLIER_INVOICE", "SUPPLIER_INVOICE", inv.invoice_id, None, inv)
    db.commit()
    return to_json_safe(inv)


@router.get("/client-ipcs")
def list_client_ipcs(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    q = apply_project_filter(select(ClientIpc).order_by(ClientIpc.ipc_id.desc()), ClientIpc.project_id, scoped_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/client-ipcs")
def create_client_ipc(
    payload: CreateClientIpcIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "FINANCE", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    proj = ensure_project_editable(db, payload.project_id, actor)
    ret = round(payload.gross_claim * float(proj.retention_pct) / 100.0, 2)
    cert_val = round(max(0.0, payload.gross_claim - ret - payload.advance_recovery), 2)
    vat = round(cert_val * 0.05, 2)
    net_rec = round(cert_val + vat, 2)

    ipc = ClientIpc(
        project_id=proj.project_id,
        ipc_no=payload.ipc_no,
        valuation_date=payload.valuation_date,
        gross_claim=payload.gross_claim,
        retention=ret,
        advance_recovery=payload.advance_recovery,
        certified_value=cert_val,
        vat_amount=vat,
        net_receivable=net_rec,
        created_by_id=actor.user_id,
        status="SUBMITTED",
    )
    db.add(ipc)
    db.flush()
    create_approval_request(db, "CLIENT_IPC", ipc.ipc_id, "IPC_CERTIFICATION", "CLIENT_CERTIFICATION")
    record_audit_event(db, actor.user_id, "SUBMIT_IPC", "CLIENT_IPC", ipc.ipc_id, None, ipc)
    db.commit()
    return to_json_safe(ipc)


@router.post("/client-ipcs/{ipc_id}/decision")
def decide_client_ipc(
    ipc_id: int,
    payload: IpcDecisionIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "FINANCE", "MANAGEMENT_APPROVER")),
):
    ipc = db.get(ClientIpc, ipc_id)
    if not ipc:
        raise HTTPException(status_code=404, detail="Client IPC not found")
    ensure_project_editable(db, ipc.project_id, actor)
    if payload.decision == "CERTIFIED":
        ipc.status = "CERTIFIED"
        ipc.query_reason = None
    else:
        ipc.status = "QUERY_REJECTED"
        ipc.query_reason = payload.query_reason or "Engineer query raised"
    record_approval_decision(db, "CLIENT_IPC", ipc.ipc_id, actor.user_id, payload.decision, payload.query_reason)
    record_audit_event(db, actor.user_id, f"IPC_{payload.decision}", "CLIENT_IPC", ipc.ipc_id, None, ipc)
    db.commit()
    return to_json_safe(ipc)


@router.post("/client-ipcs/{ipc_id}/resubmit")
def resubmit_client_ipc(
    ipc_id: int,
    gross_claim: float,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ESTIMATOR_QS", "FINANCE", "PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    ipc = db.get(ClientIpc, ipc_id)
    if not ipc:
        raise HTTPException(status_code=404, detail="Client IPC not found")
    proj = ensure_project_editable(db, ipc.project_id, actor)
    ret = round(gross_claim * float(proj.retention_pct) / 100.0, 2)
    cert_val = round(max(0.0, gross_claim - ret - float(ipc.advance_recovery)), 2)
    vat = round(cert_val * 0.05, 2)
    ipc.gross_claim = gross_claim
    ipc.retention = ret
    ipc.certified_value = cert_val
    ipc.vat_amount = vat
    ipc.net_receivable = round(cert_val + vat, 2)
    ipc.status = "SUBMITTED"
    create_approval_request(db, "CLIENT_IPC", ipc.ipc_id, "IPC_CERTIFICATION", "CLIENT_CERTIFICATION")
    record_audit_event(db, actor.user_id, "RESUBMIT_IPC", "CLIENT_IPC", ipc.ipc_id, None, ipc)
    db.commit()
    return to_json_safe(ipc)


@router.get("/payments")
def list_payments(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    if scoped_ids is None:
        pq = select(PaymentVoucher).order_by(PaymentVoucher.payment_id.desc())
    else:
        inv_ids = list(db.execute(_scoped_invoice_query(db, scoped_ids).with_only_columns(SupplierInvoice.invoice_id)).scalars().all())
        ipc_ids = list(
            db.execute(apply_project_filter(select(ClientIpc.ipc_id), ClientIpc.project_id, scoped_ids)).scalars().all()
        )
        pq = _scoped_payment_query(db, scoped_ids, inv_ids, ipc_ids)
    return paginate_select(request, response, db, pq, page)


@router.post("/payments")
def create_payment(
    payload: CreatePaymentIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("FINANCE", "MANAGEMENT_APPROVER")),
):
    if payload.pdc_clearance_status not in _VALID_PDC_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid pdc_clearance_status. Expected PENDING, CLEARED, or BOUNCED.")
    if payload.ipc_id:
        ipc = db.get(ClientIpc, payload.ipc_id)
        if not ipc:
            raise HTTPException(status_code=404, detail="Client IPC not found")
        ensure_project_editable(db, ipc.project_id, actor)
    if payload.invoice_id:
        inv = db.get(SupplierInvoice, payload.invoice_id)
        if not inv:
            raise HTTPException(status_code=404, detail="Supplier Invoice not found")
        if payload.supplier_id is not None and inv.supplier_id != payload.supplier_id:
            raise HTTPException(status_code=400, detail="Supplier Invoice does not match payment supplier.")
        inv_pid = _resolve_invoice_project_id(db, inv)
        if inv_pid is not None:
            ensure_project_editable(db, inv_pid, actor)
    pv = PaymentVoucher(**payload.model_dump(), status="SETTLED")
    db.add(pv)
    if payload.ipc_id and payload.direction == "INCOMING":
        ipc = db.get(ClientIpc, payload.ipc_id)
        if ipc:
            ipc.collected_amount = round(float(ipc.collected_amount) + payload.amount, 2)
            if float(ipc.collected_amount) >= float(ipc.net_receivable):
                ipc.status = "PAID"
    db.flush()
    record_audit_event(db, actor.user_id, "PAYMENT_SETTLEMENT", "PAYMENT_VOUCHER", pv.payment_id, None, pv)
    db.commit()
    return to_json_safe(pv)


@router.post("/payments/{payment_id}/clear-pdc")
def clear_pdc_payment(
    payment_id: int,
    status: str = "CLEARED",
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("FINANCE", "MANAGEMENT_APPROVER")),
):
    if status not in _VALID_PDC_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid PDC status. Expected PENDING, CLEARED, or BOUNCED.")
    pv = db.get(PaymentVoucher, payment_id)
    if not pv:
        raise HTTPException(status_code=404, detail="Payment Voucher not found")
    if pv.ipc_id:
        ipc = db.get(ClientIpc, pv.ipc_id)
        if ipc:
            ensure_project_editable(db, ipc.project_id, actor)
    if pv.invoice_id:
        inv = db.get(SupplierInvoice, pv.invoice_id)
        if inv:
            inv_pid = _resolve_invoice_project_id(db, inv)
            if inv_pid is not None:
                ensure_project_editable(db, inv_pid, actor)
    pv.pdc_clearance_status = status
    record_audit_event(db, actor.user_id, f"PDC_{status}", "PAYMENT_VOUCHER", pv.payment_id, None, pv)
    db.commit()
    return to_json_safe(pv)


@router.get("/bundle")
def get_stage56_bundle(
    request: Request,
    project_id: int | None = None,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*FINANCE_VIEW_ROLES)),
):
    scoped_ids = resolve_scoped_project_ids(db, user, project_id)
    rec_q = apply_project_filter(select(MaterialReconciliation).order_by(MaterialReconciliation.reconciliation_id.desc()), MaterialReconciliation.project_id, scoped_ids)
    sub_q = apply_project_filter(select(Subcontract).order_by(Subcontract.subcontract_id.desc()), Subcontract.project_id, scoped_ids)
    ipc_q = apply_project_filter(select(ClientIpc).order_by(ClientIpc.ipc_id.desc()), ClientIpc.project_id, scoped_ids)

    subs = db.execute(sub_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    cert_q = select(SubcontractCertificate).order_by(SubcontractCertificate.certificate_id.desc())
    if scoped_ids is not None:
        all_sub_ids = list(
            db.execute(apply_project_filter(select(Subcontract.subcontract_id), Subcontract.project_id, scoped_ids)).scalars().all()
        )
        cert_q = cert_q.where(SubcontractCertificate.subcontract_id.in_(all_sub_ids)) if all_sub_ids else cert_q.where(SubcontractCertificate.subcontract_id == -1)

    inv_q = _scoped_invoice_query(db, scoped_ids)
    all_inv_ids = list(db.execute(inv_q.with_only_columns(SupplierInvoice.invoice_id)).scalars().all()) if scoped_ids is not None else []
    all_ipc_ids = (
        list(db.execute(apply_project_filter(select(ClientIpc.ipc_id), ClientIpc.project_id, scoped_ids)).scalars().all())
        if scoped_ids is not None
        else []
    )
    pay_q = _scoped_payment_query(db, scoped_ids, all_inv_ids, all_ipc_ids)

    payload = {
        "reconciliations": [to_json_safe(r) for r in db.execute(rec_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "subcontracts": [to_json_safe(s) for s in subs],
        "subcontract_certificates": [to_json_safe(c) for c in db.execute(cert_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "supplier_invoices": [to_json_safe(i) for i in db.execute(inv_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "client_ipcs": [to_json_safe(i) for i in db.execute(ipc_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "payments": [to_json_safe(p) for p in db.execute(pay_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
    }
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {
                "reconciliations": count_stmt_rows(db, rec_q),
                "subcontracts": count_stmt_rows(db, sub_q),
                "subcontract_certificates": count_stmt_rows(db, cert_q),
                "supplier_invoices": count_stmt_rows(db, inv_q),
                "client_ipcs": count_stmt_rows(db, ipc_q),
                "payments": count_stmt_rows(db, pay_q),
            },
        }
    return payload


@router.get("/closures/{project_id}/scan")
def scan_closure_exceptions(project_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ensure_project_access(db, user, project_id)
    open_pos = db.execute(
        select(func.count(PurchaseOrder.po_id)).where(PurchaseOrder.project_id == project_id, PurchaseOrder.status.in_(["DRAFT", "PENDING_APPROVAL", "ISSUED"]))
    ).scalar_one()
    open_wos = db.execute(
        select(func.count(WorkOrder.work_order_id)).where(WorkOrder.project_id == project_id, WorkOrder.status.notin_(["COMPLETED", "CLOSED"]))
    ).scalar_one()
    open_ncrs = db.execute(
        select(func.count(DailyProgress.progress_id))
        .join(WorkOrder, WorkOrder.work_order_id == DailyProgress.work_order_id)
        .where(WorkOrder.project_id == project_id, DailyProgress.status == "NCR_REWORK")
    ).scalar_one()
    pending_recon = db.execute(
        select(func.count(MaterialReconciliation.reconciliation_id)).where(
            MaterialReconciliation.project_id == project_id, MaterialReconciliation.status == "PENDING_INVESTIGATION"
        )
    ).scalar_one()
    return {
        "project_id": project_id,
        "open_pos": int(open_pos or 0),
        "open_work_orders": int(open_wos or 0),
        "open_ncrs": int(open_ncrs or 0),
        "pending_reconciliations": int(pending_recon or 0),
        "has_exceptions": bool((open_pos or 0) + (open_wos or 0) + (open_ncrs or 0) + (pending_recon or 0) > 0),
    }


@router.post("/closures")
def close_project(
    payload: ProjectClosureIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "MANAGEMENT_APPROVER")),
):
    proj = ensure_project_access(db, actor, payload.project_id)
    checks = [
        payload.quality_cleared,
        payload.stock_reconciled,
        payload.open_po_closed,
        payload.final_accounts_settled,
        payload.timesheets_approved,
        payload.equipment_demobilized,
        payload.handover_signed,
    ]
    if not all(checks):
        raise HTTPException(status_code=400, detail="All 7 closure checklist items must be completed.")

    scan = scan_closure_exceptions(payload.project_id, db, actor)
    has_waiver = bool(payload.waiver_reason and actor.role in ("ADMIN", "MANAGEMENT_APPROVER"))
    if (scan["has_exceptions"] or not payload.mandatory_exceptions_resolved) and not has_waiver:
        raise HTTPException(
            status_code=400,
            detail="Mandatory exceptions remain open. Resolve them or provide a formal Management Waiver (MANAGEMENT_APPROVER / ADMIN).",
        )

    existing = db.execute(select(ProjectClosure).where(ProjectClosure.project_id == payload.project_id)).scalar_one_or_none()
    if existing:
        existing.status = "CLOSED"
        existing.closure_date = payload.closure_date
        existing.waiver_reason = payload.waiver_reason
        if has_waiver:
            existing.waiver_authorized_by_id = actor.user_id
        cl = existing
    else:
        cl = ProjectClosure(
            **payload.model_dump(),
            waiver_authorized_by_id=actor.user_id if has_waiver else None,
            status="CLOSED",
        )
        db.add(cl)

    proj.status = "CLOSED_READ_ONLY"
    db.flush()
    record_audit_event(db, actor.user_id, "CLOSE_PROJECT", "PROJECT_CLOSURE", cl.closure_id, None, cl)
    db.commit()
    return to_json_safe(cl)


@router.post("/closures/{project_id}/reopen")
def reopen_project(
    project_id: int,
    reason: str,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("MANAGEMENT_APPROVER")),
):
    proj = ensure_project_access(db, actor, project_id)
    closure = db.execute(select(ProjectClosure).where(ProjectClosure.project_id == project_id)).scalar_one_or_none()
    if closure:
        closure.status = "REOPENED"
    proj.status = "REOPENED_CONTROLLED"
    record_audit_event(db, actor.user_id, "CONTROLLED_REOPEN", "PROJECT", proj.project_id, None, {"reason": reason})
    db.commit()
    return to_json_safe(proj)


@router.get("/dashboard")
def project_control_dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    scoped_ids = resolve_scoped_project_ids(db, user, None)
    projects = db.execute(
        apply_project_filter(select(Project).order_by(Project.project_id.desc()), Project.project_id, scoped_ids)
    ).scalars().all()

    boq_map = dict(
        db.execute(
            apply_project_filter(
                select(BoqRevision.project_id, func.coalesce(func.max(BoqRevision.total_cost_estimate), 0))
                .where(BoqRevision.status == "APPROVED")
                .group_by(BoqRevision.project_id),
                BoqRevision.project_id,
                scoped_ids,
            )
        ).all()
    )
    lpo_map = dict(
        db.execute(
            apply_project_filter(
                select(PurchaseOrder.project_id, func.coalesce(func.sum(PurchaseOrder.subtotal_ex_vat), 0))
                .where(PurchaseOrder.status.in_(["ISSUED", "PARTIALLY_RECEIVED", "RECEIVED"]))
                .group_by(PurchaseOrder.project_id),
                PurchaseOrder.project_id,
                scoped_ids,
            )
        ).all()
    )
    sub_map = dict(
        db.execute(
            apply_project_filter(
                select(Subcontract.project_id, func.coalesce(func.sum(Subcontract.contract_value), 0))
                .where(Subcontract.status == "ACTIVE")
                .group_by(Subcontract.project_id),
                Subcontract.project_id,
                scoped_ids,
            )
        ).all()
    )
    lab_eq_map = dict(
        db.execute(
            apply_project_filter(
                select(WorkOrder.project_id, func.coalesce(func.sum(DailyProgress.labour_cost + DailyProgress.equipment_cost), 0))
                .join(WorkOrder, WorkOrder.work_order_id == DailyProgress.work_order_id)
                .where(DailyProgress.status == "APPROVED")
                .group_by(WorkOrder.project_id),
                WorkOrder.project_id,
                scoped_ids,
            )
        ).all()
    )
    mat_map = dict(
        db.execute(
            apply_project_filter(
                select(StockLedger.project_id, func.coalesce(func.sum(-StockLedger.qty_delta * StockLedger.unit_cost), 0))
                .where(StockLedger.txn_type == "ISSUE_WO", StockLedger.project_id.isnot(None))
                .group_by(StockLedger.project_id),
                StockLedger.project_id,
                scoped_ids,
            )
        ).all()
    )
    ipc_rows = db.execute(
        apply_project_filter(
            select(
                ClientIpc.project_id,
                func.coalesce(func.sum(ClientIpc.certified_value).filter(ClientIpc.status.in_(["CERTIFIED", "INVOICED", "PAID"])), 0),
                func.coalesce(func.sum(ClientIpc.collected_amount), 0),
            ).group_by(ClientIpc.project_id),
            ClientIpc.project_id,
            scoped_ids,
        )
    ).all()
    ipc_map = {pid: (float(cert or 0), float(coll or 0)) for pid, cert, coll in ipc_rows}

    wo_rows = db.execute(
        apply_project_filter(
            select(
                WorkOrder.project_id,
                func.coalesce(func.sum(WorkOrder.planned_qty), 0),
                func.coalesce(func.sum(WorkOrder.accepted_qty), 0),
            ).group_by(WorkOrder.project_id),
            WorkOrder.project_id,
            scoped_ids,
        )
    ).all()
    wo_map = {pid: (float(pl or 0), float(acc or 0)) for pid, pl, acc in wo_rows}

    rows = []
    for p in projects:
        pid = p.project_id
        boq_cost = float(boq_map.get(pid, 0) or 0)
        committed_cost = round(float(lpo_map.get(pid, 0) or 0) + float(sub_map.get(pid, 0) or 0), 2)
        actual_cost = round(float(lab_eq_map.get(pid, 0) or 0) + float(mat_map.get(pid, 0) or 0), 2)
        certified_ipc, cash_collected = ipc_map.get(pid, (0.0, 0.0))
        wo_planned, wo_acc = wo_map.get(pid, (0.0, 0.0))
        progress_pct = round((wo_acc / wo_planned * 100.0), 1) if wo_planned > 0 else 0.0

        rows.append({
            "project_id": pid,
            "project_code": p.project_code,
            "project_name": p.project_name,
            "status": p.status,
            "baseline_approved": p.baseline_approved,
            "contract_value": float(p.contract_value),
            "baseline_cost": boq_cost,
            "committed_cost": committed_cost,
            "actual_cost": actual_cost,
            "certified_ipc": certified_ipc,
            "cash_collected": cash_collected,
            "progress_pct": progress_pct,
        })

    if scoped_ids is None:
        pending_approvals = int(
            db.execute(select(func.count(ApprovalRequest.approval_id)).where(ApprovalRequest.status == "PENDING")).scalar_one() or 0
        )
    else:
        pending_approvals = sum([
            int(db.execute(apply_project_filter(select(func.count(BoqRevision.boq_revision_id)).where(BoqRevision.status == "PENDING_APPROVAL"), BoqRevision.project_id, scoped_ids)).scalar_one() or 0),
            int(db.execute(apply_project_filter(select(func.count(PurchaseOrder.po_id)).where(PurchaseOrder.status == "PENDING_APPROVAL"), PurchaseOrder.project_id, scoped_ids)).scalar_one() or 0),
            int(db.execute(apply_project_filter(select(func.count(ClientIpc.ipc_id)).where(ClientIpc.status == "SUBMITTED"), ClientIpc.project_id, scoped_ids)).scalar_one() or 0),
            int(db.execute(apply_project_filter(select(func.count(MaterialReconciliation.reconciliation_id)).where(MaterialReconciliation.status == "PENDING_INVESTIGATION"), MaterialReconciliation.project_id, scoped_ids)).scalar_one() or 0),
        ])
    pending_actions: dict = {
        "employee_rates": [],
        "client_terms": [],
        "supplier_verifications": [],
        "material_rates": [],
        "total": 0,
    }
    if user.role in ("ADMIN", "FINANCE"):
        pending_emp = (
            db.execute(
                select(Employee)
                .where(Employee.status == "ACTIVE", Employee.hourly_cost_rate <= 0)
                .order_by(Employee.employee_id)
            )
            .scalars()
            .all()
        )
        pending_cust = (
            db.execute(
                select(Customer)
                .where(
                    Customer.status == "ACTIVE",
                    or_(Customer.trn.is_(None), Customer.trn == "", Customer.billing_terms == "Pending Finance Terms"),
                )
                .order_by(Customer.customer_id)
            )
            .scalars()
            .all()
        )
        pending_sup = (
            db.execute(
                select(Supplier)
                .where(Supplier.approval_status != "INACTIVE", Supplier.trn_status == "PENDING")
                .order_by(Supplier.supplier_id)
            )
            .scalars()
            .all()
        )
        pending_mat = (
            db.execute(
                select(Material)
                .where(Material.status == "ACTIVE", Material.standard_rate <= 0)
                .order_by(Material.material_id)
            )
            .scalars()
            .all()
        )
        pending_actions = {
            "employee_rates": [to_json_safe(e) for e in pending_emp],
            "client_terms": [to_json_safe(c) for c in pending_cust],
            "supplier_verifications": [to_json_safe(s) for s in pending_sup],
            "material_rates": [to_json_safe(m) for m in pending_mat],
            "total": len(pending_emp) + len(pending_cust) + len(pending_sup) + len(pending_mat),
        }

    return {
        "projects": rows,
        "pending_actions": pending_actions,
        "summary": {
            "total_projects": len(rows),
            "total_contract_value": round(sum(r["contract_value"] for r in rows), 2),
            "total_commitments": round(sum(r["committed_cost"] for r in rows), 2),
            "total_actual_cost": round(sum(r["actual_cost"] for r in rows), 2),
            "total_certified_ipc": round(sum(r["certified_ipc"] for r in rows), 2),
            "total_cash_collected": round(sum(r["cash_collected"] for r in rows), 2),
            "pending_approvals": pending_approvals,
        },
    }
