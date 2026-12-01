from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ApprovalAction,
    ApprovalRequest,
    AuditEvent,
    BoqRevision,
    ClientIpc,
    MaterialReconciliation,
    PurchaseOrder,
    PurchaseRequisition,
    User,
)
from app.services.audit import to_json_safe
from app.services.auth import require_roles
from app.services.pagination import (
    BundleLimitParams,
    PaginationParams,
    count_stmt_rows,
    is_v1_request,
    paginate_select,
)
from app.services.workflow import resolve_scoped_project_ids

router = APIRouter(prefix="/governance", tags=["Workflow & Audit"])


def _scoped_approval_clauses(db: Session, scoped_ids: set[int]):
    if not scoped_ids:
        return []
    entity_queries = [
        ("BOQ_REVISION", select(BoqRevision.boq_revision_id).where(BoqRevision.project_id.in_(scoped_ids))),
        ("PURCHASE_REQUISITION", select(PurchaseRequisition.pr_id).where(PurchaseRequisition.project_id.in_(scoped_ids))),
        ("PURCHASE_ORDER", select(PurchaseOrder.po_id).where(PurchaseOrder.project_id.in_(scoped_ids))),
        (
            "MATERIAL_RECONCILIATION",
            select(MaterialReconciliation.reconciliation_id).where(MaterialReconciliation.project_id.in_(scoped_ids)),
        ),
        ("CLIENT_IPC", select(ClientIpc.ipc_id).where(ClientIpc.project_id.in_(scoped_ids))),
    ]
    clauses = []
    for entity_type, stmt in entity_queries:
        ids = list(db.execute(stmt).scalars().all())
        if ids:
            clauses.append((ApprovalRequest.entity_type == entity_type) & ApprovalRequest.entity_id.in_(ids))
    return clauses


@router.get("/approvals")
def list_approvals(
    request: Request,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "PROCUREMENT_OFFICER", "FINANCE")),
):
    scoped_ids = resolve_scoped_project_ids(db, user)
    if scoped_ids is None:
        req_q = select(ApprovalRequest).order_by(ApprovalRequest.approval_id.desc())
        act_q = select(ApprovalAction).order_by(ApprovalAction.action_id.desc())
    else:
        clauses = _scoped_approval_clauses(db, scoped_ids)
        if not clauses:
            req_q = select(ApprovalRequest).where(ApprovalRequest.approval_id == -1)
            act_q = select(ApprovalAction).where(ApprovalAction.action_id == -1)
        else:
            req_filter = or_(*clauses)
            req_q = select(ApprovalRequest).where(req_filter).order_by(ApprovalRequest.approval_id.desc())
            act_q = (
                select(ApprovalAction)
                .where(ApprovalAction.approval_id.in_(select(ApprovalRequest.approval_id).where(req_filter)))
                .order_by(ApprovalAction.action_id.desc())
            )
    req_total = count_stmt_rows(db, req_q)
    act_total = count_stmt_rows(db, act_q)
    reqs = [to_json_safe(r) for r in db.execute(req_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()]
    acts = [to_json_safe(a) for a in db.execute(act_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()]
    payload = {"requests": reqs, "actions": acts}
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {"requests": req_total, "actions": act_total},
        }
    return payload


@router.get("/audit-events")
def list_audit_events(
    request: Request,
    response: Response,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "FINANCE")),
):
    q = select(AuditEvent).order_by(AuditEvent.audit_id.desc())
    return paginate_select(request, response, db, q, page)
