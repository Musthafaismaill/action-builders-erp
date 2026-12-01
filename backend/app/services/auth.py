from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.middleware.observability import set_request_user_id
from app.models import LoginAttempt, User

bearer_scheme = HTTPBearer(auto_error=False)

VALID_ROLES = (
    "ADMIN",
    "MANAGEMENT_APPROVER",
    "PROJECT_MANAGER",
    "ESTIMATOR_QS",
    "SITE_ENGINEER",
    "SITE_SUPERVISOR",
    "PROCUREMENT_OFFICER",
    "STOREKEEPER",
    "QA_QC_INSPECTOR",
    "FINANCE",
)


def validate_password_strength(password: str):
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long.")
    classes = sum([
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ])
    if classes < 3:
        raise HTTPException(
            status_code=400,
            detail="Password must include at least 3 character types (uppercase, lowercase, number, symbol).",
        )


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"{salt}${dk}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, dk = stored_hash.split("$", 1)
        check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(check, dk)
    except Exception:
        return False


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.user_id),
        "email": user.email,
        "role": user.role,
        "tv": int(user.token_version or 1),
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        payload = jwt.decode(creds.credentials, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        user_id = int(payload["sub"])
        token_tv = payload.get("tv")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or deactivated")
    if token_tv is not None and int(token_tv) != int(user.token_version or 1):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked — please sign in again")
    set_request_user_id(user.user_id)
    return user


def require_roles(*allowed_roles: str):
    authorized = allowed_roles if "ADMIN" in allowed_roles else (*allowed_roles, "ADMIN")
    authorized_text = ", ".join(authorized)

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role == "ADMIN" or user.role in allowed_roles:
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Due to role-based access, '{user.role}' cannot perform this action. Authorized: {authorized_text}",
        )
    return _checker


def extract_client_ip(request: Request) -> str:
    return request.client.host if request.client and request.client.host else "unknown"


def _rate_keys(ip: str, email: str) -> tuple[str, str, str]:
    clean_email = email.strip().lower()
    return f"ip_email:{ip}:{clean_email}", f"ip:{ip}", f"email:{clean_email}"


def check_login_rate_limit(db: Session, ip: str, email: str):
    now = datetime.utcnow()
    ip_email_key, ip_key, email_key = _rate_keys(ip, email)
    for key in (ip_email_key, ip_key, email_key):
        rec = db.execute(select(LoginAttempt).where(LoginAttempt.rate_key == key)).scalar_one_or_none()
        if rec and rec.locked_until and rec.locked_until > now:
            secs = max(1, int((rec.locked_until - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many failed login attempts. Try again in {secs} seconds.",
            )


def _bump_bucket(db: Session, key: str, limit: int, window_minutes: int, now: datetime) -> bool:
    rec = db.execute(select(LoginAttempt).where(LoginAttempt.rate_key == key)).scalar_one_or_none()
    window = timedelta(minutes=window_minutes)
    if not rec:
        rec = LoginAttempt(rate_key=key, failed_count=1, window_started_at=now, locked_until=None)
        db.add(rec)
    elif now - rec.window_started_at > window:
        rec.failed_count = 1
        rec.window_started_at = now
        rec.locked_until = None
    else:
        rec.failed_count += 1

    if rec.failed_count >= limit:
        rec.locked_until = now + window
        return True
    return False


def record_login_failure(db: Session, ip: str, email: str) -> bool:
    now = datetime.utcnow()
    ip_email_key, ip_key, email_key = _rate_keys(ip, email)
    locked_email_ip = _bump_bucket(db, ip_email_key, settings.LOGIN_MAX_ATTEMPTS, settings.LOGIN_WINDOW_MINUTES, now)
    locked_ip = _bump_bucket(db, ip_key, settings.LOGIN_MAX_ATTEMPTS * 4, settings.LOGIN_WINDOW_MINUTES, now)
    locked_acct = _bump_bucket(db, email_key, settings.LOGIN_MAX_ATTEMPTS * 3, settings.LOGIN_WINDOW_MINUTES * 3, now)
    db.commit()
    return locked_email_ip or locked_ip or locked_acct


def clear_login_failures(db: Session, ip: str, email: str):
    ip_email_key, _, email_key = _rate_keys(ip, email)
    for key in (ip_email_key, email_key):
        rec = db.execute(select(LoginAttempt).where(LoginAttempt.rate_key == key)).scalar_one_or_none()
        if rec:
            db.delete(rec)
    db.commit()
