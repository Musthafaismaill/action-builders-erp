from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ApprovalAction, ApprovalRequest, Project, ProjectMember, User

GLOBAL_PROJECT_ROLES = {"ADMIN", "MANAGEMENT_APPROVER", "FINANCE"}
ACTIVE_STATUSES = {"ACTIVE", "INACTIVE"}


def normalize_master_status(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().upper()
    if normalized not in ACTIVE_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status '{value}'. Allowed: ACTIVE, INACTIVE.")
    return normalized


def validate_uae_trn(trn: str | None) -> str | None:
    if trn is None:
        return None
    cleaned = trn.strip()
    if not cleaned:
        return None
    if not cleaned.isdigit() or len(cleaned) != 15:
        raise HTTPException(status_code=400, detail="UAE TRN must be exactly 15 digits.")
    return cleaned


def ensure_unique_code(db: Session, model, column, code_value: str, label: str, pk_column=None, exclude_id: int | None = None):
    stmt = select(model).where(column == code_value)
    if pk_column is not None and exclude_id is not None:
        stmt = stmt.where(pk_column != exclude_id)
    if db.execute(stmt).scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"{label} code '{code_value}' already exists.")


def ensure_active_master(
    db: Session,
    model,
    entity_id: int,
    label: str,
    status_attr: str = "status",
    inactive_value: str = "INACTIVE",
):
    obj = db.get(model, entity_id)
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    if getattr(obj, status_attr, "ACTIVE") == inactive_value:
        raise HTTPException(status_code=400, detail=f"{label} #{entity_id} is INACTIVE and cannot be used for new transactions.")
    return obj


def resolve_pending_entity_requests(
    db: Session,
    entity_type: str,
    entity_id: int,
    approver_id: int,
    comments: str,
):
    pending = (
        db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.entity_type == entity_type,
                ApprovalRequest.entity_id == entity_id,
                ApprovalRequest.status == "PENDING",
            )
        )
        .scalars()
        .all()
    )
    for req in pending:
        req.status = "APPROVED"
        db.add(ApprovalAction(approval_id=req.approval_id, approver_id=approver_id, decision="APPROVED", comments=comments))


def get_accessible_project_ids(db: Session, user: User) -> set[int] | None:
    """Returns None for unrestricted global roles, or the set of project IDs the user belongs to."""
    if user.role in GLOBAL_PROJECT_ROLES:
        return None
    member_pids = set(
        db.execute(select(ProjectMember.project_id).where(ProjectMember.user_id == user.user_id)).scalars().all()
    )
    pm_pids = set(
        db.execute(select(Project.project_id).where(Project.project_manager_id == user.user_id)).scalars().all()
    )
    return member_pids | pm_pids


def ensure_project_access(db: Session, user: User, project_id: int) -> Project:
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    if user.role in GLOBAL_PROJECT_ROLES:
        return proj
    if proj.project_manager_id == user.user_id:
        return proj
    member = db.execute(
        select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.user_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not assigned as a team member on project '{proj.project_code}'.",
        )
    return proj


def resolve_scoped_project_ids(db: Session, user: User, project_id: int | None = None) -> set[int] | None:
    """Validates explicit project_id access and returns either {project_id}, accessible IDs, or None (all)."""
    if project_id is not None:
        ensure_project_access(db, user, project_id)
        return {project_id}
    return get_accessible_project_ids(db, user)


def apply_project_filter(stmt, column, scoped_ids: set[int] | None):
    if scoped_ids is None:
        return stmt
    if not scoped_ids:
        return stmt.where(column == -1)
    return stmt.where(column.in_(scoped_ids))


def ensure_project_editable(db: Session, project_id: int, actor: User | None = None) -> Project:
    proj = ensure_project_access(db, actor, project_id) if actor else db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    if proj.status == "CLOSED_READ_ONLY":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Project '{proj.project_code}' is CLOSED (Read-Only). Controlled reopening is required before modifications.",
        )
    return proj


def enforce_segregation_of_duties(actor: User, creator_id: int | None, doc_label: str):
    """Prevents users from approving documents they created unless overridden by ADMIN/MANAGEMENT_APPROVER."""
    if settings.ALLOW_PM_SELF_APPROVAL or actor.role in ("ADMIN", "MANAGEMENT_APPROVER"):
        return
    if creator_id is not None and creator_id == actor.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Segregation of Duties: You cannot approve a {doc_label} that you created.",
        )


def create_approval_request(db: Session, entity_type: str, entity_id: int, workflow_type: str, current_step: str) -> ApprovalRequest:
    req = ApprovalRequest(
        entity_type=entity_type,
        entity_id=entity_id,
        workflow_type=workflow_type,
        current_step=current_step,
        status="PENDING",
    )
    db.add(req)
    db.flush()
    return req


def record_approval_decision(
    db: Session,
    entity_type: str,
    entity_id: int,
    approver_id: int,
    decision: str,
    comments: str | None = None,
):
    req = db.execute(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.entity_type == entity_type,
            ApprovalRequest.entity_id == entity_id,
            ApprovalRequest.status == "PENDING",
        )
        .order_by(ApprovalRequest.approval_id.desc())
    ).scalar_one_or_none()

    if not req:
        req = create_approval_request(db, entity_type, entity_id, entity_type, "APPROVAL")

    req.status = decision
    act = ApprovalAction(
        approval_id=req.approval_id,
        approver_id=approver_id,
        decision=decision,
        comments=comments,
    )
    db.add(act)
    return req
