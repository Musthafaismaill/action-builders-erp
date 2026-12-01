from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Branch, Company, Customer, Project, ProjectMember, Site, StorageLocation, User, Warehouse
from app.services.audit import record_audit_event, to_json_safe
from app.services.auth import (
    VALID_ROLES,
    check_login_rate_limit,
    clear_login_failures,
    create_access_token,
    extract_client_ip,
    get_current_user,
    hash_password,
    record_login_failure,
    require_roles,
    validate_password_strength,
    verify_password,
)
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
    ensure_unique_code,
    get_accessible_project_ids,
    normalize_master_status,
    resolve_pending_entity_requests,
    validate_uae_trn,
)

router = APIRouter(prefix="/org", tags=["Auth & Organization"])


class LoginRequest(BaseModel):
    email: str
    password: str


class CreateUserRequest(BaseModel):
    email: str
    full_name: str
    password: str
    role: str
    branch_id: int | None = None


class UpdateUserRequest(BaseModel):
    full_name: str | None = None
    role: str | None = None
    branch_id: int | None = None
    is_active: bool | None = None
    new_password: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ProjectMemberRequest(BaseModel):
    user_id: int
    project_role: str = "SITE_ENGINEER"


class CreateBranchRequest(BaseModel):
    company_id: int = 1
    branch_code: str
    name: str


class UpdateBranchRequest(BaseModel):
    name: str | None = None
    status: str | None = None


class CreateCustomerRequest(BaseModel):
    customer_code: str
    legal_name: str
    trn: str | None = None
    billing_terms: str | None = None


class UpdateCustomerRequest(BaseModel):
    legal_name: str | None = None
    trn: str | None = None
    billing_terms: str | None = None
    status: str | None = None


class CreateProjectRequest(BaseModel):
    customer_id: int
    branch_id: int
    project_code: str
    project_name: str
    project_manager_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    contract_value: float = 0
    retention_pct: float = 10.0
    advance_pct: float = 10.0


class CreateSiteRequest(BaseModel):
    project_id: int
    site_code: str
    name: str
    address: str | None = None


class UpdateSiteRequest(BaseModel):
    name: str | None = None
    address: str | None = None
    status: str | None = None


class CreateWarehouseRequest(BaseModel):
    branch_id: int
    project_id: int | None = None
    warehouse_code: str
    name: str
    warehouse_type: str = "SITE_STORE"


class UpdateWarehouseRequest(BaseModel):
    name: str | None = None
    status: str | None = None


class CreateStorageLocationRequest(BaseModel):
    warehouse_id: int
    location_code: str
    location_type: str = "USABLE"


def _user_summary(u: User) -> dict:
    return {
        "user_id": u.user_id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "branch_id": u.branch_id,
        "is_active": u.is_active,
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = extract_client_ip(request)
    normalized_email = payload.email.strip().lower()
    check_login_rate_limit(db, ip, normalized_email)

    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        locked = record_login_failure(db, ip, normalized_email)
        if locked:
            record_audit_event(db, None, "LOGIN_RATE_LIMITED", "AUTH", 0, None, {"email": normalized_email, "ip": ip})
            db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account has been deactivated. Contact Admin.")

    clear_login_failures(db, ip, normalized_email)
    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _user_summary(user),
    }


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return _user_summary(user)


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    validate_password_strength(payload.new_password)
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 1) + 1
    record_audit_event(db, user.user_id, "CHANGE_PASSWORD", "USER", user.user_id, None, {"token_version": user.token_version})
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer", "message": "Password updated across active sessions."}


@router.get("/users")
def list_users(
    request: Request,
    response: Response,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return paginate_select(request, response, db, select(User).order_by(User.user_id), page, serializer=_user_summary)


@router.post("/users")
def create_user(payload: CreateUserRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles("ADMIN"))):
    normalized_email = payload.email.strip().lower()
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role '{payload.role}'")
    validate_password_strength(payload.password)
    if db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")
    u = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        branch_id=payload.branch_id,
        token_version=1,
    )
    db.add(u)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "USER", u.user_id, None, {"email": u.email, "role": u.role})
    db.commit()
    return _user_summary(u)


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.user_id == actor.user_id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own logged-in Admin account.")
    if target.user_id == actor.user_id and payload.role is not None and payload.role != actor.role:
        raise HTTPException(status_code=400, detail="You cannot demote your own logged-in Admin account.")

    before = _user_summary(target)
    bump_token = False

    if payload.full_name is not None:
        target.full_name = payload.full_name.strip()
    if payload.branch_id is not None:
        target.branch_id = payload.branch_id
    if payload.role is not None:
        if payload.role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role '{payload.role}'")
        if target.role != payload.role:
            target.role = payload.role
            bump_token = True
    if payload.is_active is not None and target.is_active != payload.is_active:
        target.is_active = payload.is_active
        bump_token = True
    if payload.new_password:
        validate_password_strength(payload.new_password)
        target.password_hash = hash_password(payload.new_password)
        bump_token = True

    if bump_token:
        target.token_version = int(target.token_version or 1) + 1

    record_audit_event(db, actor.user_id, "UPDATE_USER", "USER", target.user_id, before, {**_user_summary(target), "session_revoked": bump_token})
    db.commit()
    return _user_summary(target)


@router.get("/bootstrap")
def get_org_bootstrap(
    request: Request,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    accessible_ids = get_accessible_project_ids(db, user)
    proj_q = apply_project_filter(select(Project).order_by(Project.project_id.desc()), Project.project_id, accessible_ids)
    site_q = apply_project_filter(select(Site).order_by(Site.site_id), Site.project_id, accessible_ids)

    wh_q = select(Warehouse).order_by(Warehouse.warehouse_id)
    if accessible_ids is not None:
        wh_q = wh_q.where(or_(Warehouse.project_id.is_(None), Warehouse.project_id.in_(accessible_ids))) if accessible_ids else wh_q.where(Warehouse.project_id.is_(None))
    visible_wh = db.execute(wh_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    all_visible_wh_ids = [w_id for w_id in db.execute(wh_q.with_only_columns(Warehouse.warehouse_id)).scalars().all()]
    loc_q = select(StorageLocation).order_by(StorageLocation.location_id)
    loc_q = loc_q.where(StorageLocation.warehouse_id.in_(all_visible_wh_ids)) if all_visible_wh_ids else loc_q.where(StorageLocation.warehouse_id == -1)

    cust_q = select(Customer).order_by(Customer.customer_id)
    user_q = select(User).order_by(User.user_id)
    branch_q = select(Branch).order_by(Branch.branch_id)
    comp_q = select(Company).order_by(Company.company_id)

    payload = {
        "company": [to_json_safe(c) for c in db.execute(comp_q.limit(bundle.limit)).scalars().all()],
        "branches": [to_json_safe(b) for b in db.execute(branch_q.limit(bundle.limit)).scalars().all()],
        "customers": [to_json_safe(c) for c in db.execute(cust_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "projects": [to_json_safe(p) for p in db.execute(proj_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "sites": [to_json_safe(s) for s in db.execute(site_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "warehouses": [to_json_safe(w) for w in visible_wh],
        "locations": [to_json_safe(l) for l in db.execute(loc_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
        "users": [_user_summary(u) for u in db.execute(user_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()],
    }
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {
                "projects": count_stmt_rows(db, proj_q),
                "customers": count_stmt_rows(db, cust_q),
                "sites": count_stmt_rows(db, site_q),
                "warehouses": count_stmt_rows(db, wh_q),
                "users": count_stmt_rows(db, user_q),
            },
        }
    return payload


@router.get("/company")
def get_companies(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Company).order_by(Company.company_id), page)


@router.get("/branches")
def list_branches(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Branch).order_by(Branch.branch_id), page)


@router.post("/branches")
def create_branch(payload: CreateBranchRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles("ADMIN"))):
    code = payload.branch_code.strip().upper()
    ensure_unique_code(db, Branch, Branch.branch_code, code, "Branch")
    b = Branch(company_id=payload.company_id, branch_code=code, name=payload.name.strip())
    db.add(b)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "BRANCH", b.branch_id, None, b)
    db.commit()
    return to_json_safe(b)


@router.patch("/branches/{branch_id}")
def update_branch(
    branch_id: int,
    payload: UpdateBranchRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
):
    b = db.get(Branch, branch_id)
    if not b:
        raise HTTPException(status_code=404, detail="Branch not found")
    before = to_json_safe(b)
    if payload.name is not None:
        b.name = payload.name.strip()
    if payload.status is not None:
        b.status = normalize_master_status(payload.status) or b.status
    record_audit_event(db, actor.user_id, "UPDATE", "BRANCH", b.branch_id, before, b)
    db.commit()
    return to_json_safe(b)


@router.get("/customers")
def list_customers(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return paginate_select(request, response, db, select(Customer).order_by(Customer.customer_id), page)


@router.post("/customers")
def create_customer(
    payload: CreateCustomerRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("FINANCE", "PROJECT_MANAGER")),
):
    code = payload.customer_code.strip().upper()
    ensure_unique_code(db, Customer, Customer.customer_code, code, "Customer")
    can_edit_finance = actor.role in ("ADMIN", "FINANCE")
    raw_trn = payload.trn.strip() if payload.trn else ""
    raw_terms = payload.billing_terms.strip() if payload.billing_terms else ""
    if not can_edit_finance and (raw_trn or (raw_terms and raw_terms != "Pending Finance Terms")):
        raise HTTPException(status_code=403, detail="Only Finance or Admin can set Client TRN or billing terms.")

    if can_edit_finance:
        clean_trn = validate_uae_trn(raw_trn)
        clean_terms = raw_terms or "Net 30 Days"
    else:
        clean_trn = None
        clean_terms = "Pending Finance Terms"

    c = Customer(
        customer_code=code,
        legal_name=payload.legal_name.strip(),
        trn=clean_trn,
        billing_terms=clean_terms,
        status="ACTIVE",
    )
    db.add(c)
    db.flush()
    if not clean_trn or clean_terms == "Pending Finance Terms":
        create_approval_request(db, "CUSTOMER_FINANCE", c.customer_id, "CLIENT_FINANCE_SETUP", "FINANCE_ADMIN_TERMS_TRN")
    record_audit_event(db, actor.user_id, "CREATE", "CUSTOMER", c.customer_id, None, c)
    db.commit()
    return to_json_safe(c)


@router.patch("/customers/{customer_id}")
def update_customer(
    customer_id: int,
    payload: UpdateCustomerRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("FINANCE")),
):
    c = db.get(Customer, customer_id)
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    before = to_json_safe(c)
    if payload.legal_name is not None:
        c.legal_name = payload.legal_name.strip()
    if payload.trn is not None:
        c.trn = validate_uae_trn(payload.trn)
    if payload.billing_terms is not None:
        c.billing_terms = payload.billing_terms.strip() or "Net 30 Days"
    if payload.status is not None:
        c.status = normalize_master_status(payload.status) or c.status
    if c.trn and c.billing_terms and c.billing_terms != "Pending Finance Terms":
        resolve_pending_entity_requests(db, "CUSTOMER_FINANCE", c.customer_id, actor.user_id, "Client TRN & billing terms verified by Finance/Admin.")
    record_audit_event(db, actor.user_id, "UPDATE", "CUSTOMER", c.customer_id, before, c)
    db.commit()
    return to_json_safe(c)


@router.get("/projects")
def list_projects(request: Request, response: Response, page: PaginationParams = Depends(), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    accessible_ids = get_accessible_project_ids(db, user)
    q = apply_project_filter(select(Project).order_by(Project.project_id.desc()), Project.project_id, accessible_ids)
    return paginate_select(request, response, db, q, page)


@router.post("/projects")
def create_project(
    payload: CreateProjectRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER")),
):
    ensure_active_master(db, Customer, payload.customer_id, "Customer")
    ensure_active_master(db, Branch, payload.branch_id, "Branch")
    pm_id = payload.project_manager_id or actor.user_id
    p = Project(**payload.model_dump(exclude={"project_manager_id"}), project_manager_id=pm_id, status="SETUP")
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.project_id, user_id=actor.user_id, project_role=actor.role))
    if pm_id != actor.user_id:
        db.add(ProjectMember(project_id=p.project_id, user_id=pm_id, project_role="PROJECT_MANAGER"))
    wh = Warehouse(
        branch_id=p.branch_id,
        project_id=p.project_id,
        warehouse_code=f"WH-{p.project_code}",
        name=f"Site Store - {p.project_name}",
        warehouse_type="SITE_STORE",
    )
    db.add(wh)
    db.flush()
    db.add(StorageLocation(warehouse_id=wh.warehouse_id, location_code=f"LOC-{p.project_code}-ALLOC", location_type="PROJECT_ALLOCATED"))
    db.add(StorageLocation(warehouse_id=wh.warehouse_id, location_code=f"LOC-{p.project_code}-QUAR", location_type="QUARANTINE"))
    record_audit_event(db, actor.user_id, "CREATE", "PROJECT", p.project_id, None, p)
    db.commit()
    return to_json_safe(p)


@router.get("/projects/{project_id}/members")
def list_project_members(
    project_id: int,
    request: Request,
    response: Response,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ensure_project_access(db, user, project_id)
    q = (
        select(ProjectMember, User)
        .join(User, User.user_id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.member_id)
    )
    return paginate_select(
        request,
        response,
        db,
        q,
        page,
        scalars=False,
        serializer=lambda pair: {
            "member_id": pair[0].member_id,
            "project_id": pair[0].project_id,
            "user_id": pair[1].user_id,
            "email": pair[1].email,
            "full_name": pair[1].full_name,
            "role": pair[1].role,
            "project_role": pair[0].project_role,
            "is_active": pair[1].is_active,
        },
    )


@router.post("/projects/{project_id}/members")
def add_project_member(
    project_id: int,
    payload: ProjectMemberRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER")),
):
    ensure_project_access(db, actor, project_id)
    target = db.get(User, payload.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    existing = db.execute(
        select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == payload.user_id)
    ).scalar_one_or_none()
    if existing:
        existing.project_role = payload.project_role or target.role
        member = existing
    else:
        member = ProjectMember(project_id=project_id, user_id=payload.user_id, project_role=payload.project_role or target.role)
        db.add(member)
    db.flush()
    record_audit_event(db, actor.user_id, "ASSIGN_PROJECT_MEMBER", "PROJECT_MEMBER", member.member_id, None, member)
    db.commit()
    return to_json_safe(member)


@router.delete("/projects/{project_id}/members/{user_id}")
def remove_project_member(
    project_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER")),
):
    ensure_project_access(db, actor, project_id)
    existing = db.execute(
        select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
    ).scalar_one_or_none()
    if not existing:
        raise HTTPException(status_code=404, detail="Project member not found")
    record_audit_event(db, actor.user_id, "REMOVE_PROJECT_MEMBER", "PROJECT_MEMBER", existing.member_id, to_json_safe(existing), None)
    db.delete(existing)
    db.commit()
    return {"removed": True, "project_id": project_id, "user_id": user_id}


@router.get("/sites")
def list_sites(
    request: Request,
    response: Response,
    project_id: int | None = None,
    page: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    accessible_ids = get_accessible_project_ids(db, user)
    if project_id is not None:
        ensure_project_access(db, user, project_id)
        q = select(Site).where(Site.project_id == project_id)
    else:
        q = apply_project_filter(select(Site), Site.project_id, accessible_ids)
    return paginate_select(request, response, db, q.order_by(Site.site_id), page)


@router.post("/sites")
def create_site(
    payload: CreateSiteRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "SITE_ENGINEER")),
):
    ensure_project_editable(db, payload.project_id, actor)
    code = payload.site_code.strip().upper()
    ensure_unique_code(db, Site, Site.site_code, code, "Site")
    s = Site(project_id=payload.project_id, site_code=code, name=payload.name.strip(), address=payload.address)
    db.add(s)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "SITE", s.site_id, None, s)
    db.commit()
    return to_json_safe(s)


@router.patch("/sites/{site_id}")
def update_site(
    site_id: int,
    payload: UpdateSiteRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PROJECT_MANAGER", "SITE_ENGINEER")),
):
    s = db.get(Site, site_id)
    if not s:
        raise HTTPException(status_code=404, detail="Site not found")
    ensure_project_editable(db, s.project_id, actor)
    before = to_json_safe(s)
    if payload.name is not None:
        s.name = payload.name.strip()
    if payload.address is not None:
        s.address = payload.address
    if payload.status is not None:
        s.status = normalize_master_status(payload.status) or s.status
    record_audit_event(db, actor.user_id, "UPDATE", "SITE", s.site_id, before, s)
    db.commit()
    return to_json_safe(s)


@router.get("/warehouses")
def list_warehouses(
    request: Request,
    bundle: BundleLimitParams = Depends(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    accessible_ids = get_accessible_project_ids(db, user)
    wh_q = select(Warehouse).order_by(Warehouse.warehouse_id)
    if accessible_ids is not None:
        wh_q = wh_q.where(or_(Warehouse.project_id.is_(None), Warehouse.project_id.in_(accessible_ids))) if accessible_ids else wh_q.where(Warehouse.project_id.is_(None))
    visible_wh = db.execute(wh_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()
    all_visible_wh_ids = [w_id for w_id in db.execute(wh_q.with_only_columns(Warehouse.warehouse_id)).scalars().all()]
    loc_q = select(StorageLocation).order_by(StorageLocation.location_id)
    loc_q = loc_q.where(StorageLocation.warehouse_id.in_(all_visible_wh_ids)) if all_visible_wh_ids else loc_q.where(StorageLocation.warehouse_id == -1)
    locs = [to_json_safe(l) for l in db.execute(loc_q.limit(bundle.limit).offset(bundle.offset)).scalars().all()]
    payload = {"warehouses": [to_json_safe(w) for w in visible_wh], "locations": locs}
    if is_v1_request(request):
        payload["pagination"] = {
            "limit": bundle.limit,
            "offset": bundle.offset,
            "totals": {"warehouses": count_stmt_rows(db, wh_q), "locations": count_stmt_rows(db, loc_q)},
        }
    return payload


@router.post("/warehouses")
def create_warehouse(
    payload: CreateWarehouseRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "PROJECT_MANAGER")),
):
    ensure_active_master(db, Branch, payload.branch_id, "Branch")
    if payload.project_id is not None:
        ensure_project_editable(db, payload.project_id, actor)
    code = payload.warehouse_code.strip().upper()
    ensure_unique_code(db, Warehouse, Warehouse.warehouse_code, code, "Warehouse")
    w = Warehouse(
        branch_id=payload.branch_id,
        project_id=payload.project_id,
        warehouse_code=code,
        name=payload.name.strip(),
        warehouse_type=payload.warehouse_type,
    )
    db.add(w)
    db.flush()
    db.add(StorageLocation(warehouse_id=w.warehouse_id, location_code=f"LOC-{w.warehouse_code}-MAIN", location_type="USABLE"))
    record_audit_event(db, actor.user_id, "CREATE", "WAREHOUSE", w.warehouse_id, None, w)
    db.commit()
    return to_json_safe(w)


@router.patch("/warehouses/{warehouse_id}")
def update_warehouse(
    warehouse_id: int,
    payload: UpdateWarehouseRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "PROJECT_MANAGER")),
):
    w = db.get(Warehouse, warehouse_id)
    if not w:
        raise HTTPException(status_code=404, detail="Warehouse not found")
    if w.project_id is not None:
        ensure_project_editable(db, w.project_id, actor)
    before = to_json_safe(w)
    if payload.name is not None:
        w.name = payload.name.strip()
    if payload.status is not None:
        w.status = normalize_master_status(payload.status) or w.status
    record_audit_event(db, actor.user_id, "UPDATE", "WAREHOUSE", w.warehouse_id, before, w)
    db.commit()
    return to_json_safe(w)


@router.post("/locations")
def create_location(
    payload: CreateStorageLocationRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("STOREKEEPER", "PROJECT_MANAGER")),
):
    wh = ensure_active_master(db, Warehouse, payload.warehouse_id, "Warehouse")
    if wh.project_id is not None:
        ensure_project_editable(db, wh.project_id, actor)
    code = payload.location_code.strip().upper()
    ensure_unique_code(db, StorageLocation, StorageLocation.location_code, code, "Storage location")
    loc = StorageLocation(warehouse_id=payload.warehouse_id, location_code=code, location_type=payload.location_type)
    db.add(loc)
    db.flush()
    record_audit_event(db, actor.user_id, "CREATE", "STORAGE_LOCATION", loc.location_id, None, loc)
    db.commit()
    return to_json_safe(loc)
