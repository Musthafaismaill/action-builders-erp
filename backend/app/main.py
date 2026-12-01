from contextlib import asynccontextmanager
from pathlib import Path
import tempfile
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.middleware.idempotency import IdempotencyMiddleware
from app.middleware.observability import ObservabilityMiddleware, configure_logging, metrics_registry
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_guard import RequestValidationMiddleware
from app.routers import auth_org, files, governance, stage1_2, stage3_4, stage5_6
from app.seed import seed_initial_data

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_safety()
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)

# Registered inner-to-outer (last added wraps outermost)
app.add_middleware(IdempotencyMiddleware)
app.add_middleware(RequestValidationMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Request-ID",
        "X-Idempotent-Replayed",
        "X-Total-Count",
        "X-Limit",
        "X-Offset",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
        "Retry-After",
        "Deprecation",
        "Link",
    ],
)
app.add_middleware(ObservabilityMiddleware)


def _check_database_ready(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _check_upload_dir_writable() -> bool:
    try:
        up = Path(settings.UPLOAD_DIR)
        up.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=up, prefix=".ready_", delete=True):
            pass
        return True
    except Exception:
        return False


def _health_payload() -> dict[str, str]:
    return {"status": "ok", "version": "v1", "product": settings.APP_NAME}


def _readiness_response(db: Session) -> JSONResponse:
    db_ok = _check_database_ready(db)
    uploads_ok = _check_upload_dir_writable()
    ready = db_ok and uploads_ok
    payload = {
        "status": "ready" if ready else "not_ready",
        "database": "ok" if db_ok else "error",
        "uploads_dir": "ok" if uploads_ok else "error",
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)


def _mount_domain_routers(prefix: str, *, include_in_schema: bool) -> APIRouter:
    api_router = APIRouter(prefix=prefix, include_in_schema=include_in_schema)
    api_router.include_router(auth_org.router)
    api_router.include_router(stage1_2.router)
    api_router.include_router(stage3_4.router)
    api_router.include_router(stage5_6.router)
    api_router.include_router(governance.router)
    api_router.include_router(files.router)

    @api_router.get("/health", tags=["System"])
    def health():
        return _health_payload()

    @api_router.get("/health/ready", tags=["System"])
    def readiness(db: Session = Depends(get_db)):
        return _readiness_response(db)

    return api_router


app.include_router(_mount_domain_routers("/api/v1", include_in_schema=True))
app.include_router(_mount_domain_routers("/api", include_in_schema=False))


@app.get("/health", include_in_schema=False)
def root_health():
    return _health_payload()


@app.get("/health/ready", include_in_schema=False)
def root_readiness(db: Session = Depends(get_db)):
    return _readiness_response(db)


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics(db: Session = Depends(get_db)):
    db_ok = _check_database_ready(db)
    return PlainTextResponse(
        metrics_registry.render_prometheus(db_ok, db=db),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
