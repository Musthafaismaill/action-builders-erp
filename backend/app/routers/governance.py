from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ApprovalAction, ApprovalRequest, AuditEvent, User
from app.services.audit import to_json_safe
from app.services.auth import require_roles
from app.services.pagination import (
    BundleLimitParams,
    PaginationParams,
    count_stmt_rows,
    is_v1_request,
    paginate_select,
)

router = APIRouter(prefix="/governance", tags=["Workflow & Audit"])


@router.get("/approvals")
def list_approvals(
    request: Request,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "PROCUREMENT_OFFICER", "FINANCE")),
):
    req_q = select(ApprovalRequest).order_by(ApprovalRequest.approval_id.desc())
    act_q = select(ApprovalAction).order_by(ApprovalAction.action_id.desc())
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
