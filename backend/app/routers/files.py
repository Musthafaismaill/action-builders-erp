from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Attachment, User
from app.services.audit import record_audit_event
from app.services.auth import get_current_user
from app.services.workflow import GLOBAL_PROJECT_ROLES, ensure_project_access, ensure_project_editable

router = APIRouter(prefix="/files", tags=["Attachments"])


def _sniff_magic_type(header: bytes) -> tuple[str, str] | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if header.startswith(b"%PDF-"):
        return "application/pdf", ".pdf"
    return None


@router.post("/upload")
async def upload_attachment(
    request: Request,
    project_id: int = Form(...),
    entity_type: str = Form("GENERAL"),
    entity_id: int | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
):
    ensure_project_editable(db, project_id, actor)

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Empty file cannot be uploaded.")
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.MAX_UPLOAD_MB} MB upload limit.")

    sniffed = _sniff_magic_type(content[:32])
    if not sniffed:
        raise HTTPException(status_code=400, detail="Unsupported file type. Only JPEG, PNG, WebP, or PDF files are permitted.")
    mime_type, ext = sniffed

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    upload_root.mkdir(parents=True, exist_ok=True)
    storage_key = f"{uuid4().hex}{ext}"
    dest = (upload_root / storage_key).resolve()
    if not str(dest).startswith(str(upload_root)):
        raise HTTPException(status_code=400, detail="Invalid upload path")

    dest.write_bytes(content)

    safe_name = Path(file.filename or f"upload{ext}").name[:200]
    att = Attachment(
        project_id=project_id,
        entity_type=entity_type[:60],
        entity_id=entity_id,
        storage_key=storage_key,
        original_filename=safe_name,
        mime_type=mime_type,
        size_bytes=len(content),
        uploaded_by_id=actor.user_id,
    )
    db.add(att)
    db.flush()
    record_audit_event(db, actor.user_id, "UPLOAD_FILE", "ATTACHMENT", att.attachment_id, None, {"filename": safe_name, "mime_type": mime_type, "size_bytes": len(content)})
    db.commit()

    url_prefix = "/api/v1/files" if request.url.path.startswith("/api/v1/") else "/api/files"
    return {
        "attachment_id": att.attachment_id,
        "original_filename": att.original_filename,
        "mime_type": att.mime_type,
        "size_bytes": att.size_bytes,
        "url": f"{url_prefix}/{att.attachment_id}",
    }


@router.get("/{attachment_id}")
def download_attachment(attachment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    att = db.get(Attachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found")
    if att.project_id is not None:
        ensure_project_access(db, user, att.project_id)
    elif user.role not in GLOBAL_PROJECT_ROLES and att.uploaded_by_id != user.user_id:
        raise HTTPException(status_code=403, detail="Access denied to unscoped attachment")

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    target = (upload_root / att.storage_key).resolve()
    if not str(target).startswith(str(upload_root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="Stored file missing from disk")

    return FileResponse(
        path=str(target),
        media_type=att.mime_type,
        filename=att.original_filename,
        headers={
            "Content-Disposition": f'inline; filename="{att.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
