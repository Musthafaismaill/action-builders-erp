from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import json
import re
import anyio
import jwt
from sqlalchemy import text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.database import SessionLocal

_VALID_KEY_RE = re.compile(r"^[A-Za-z0-9._:/+=~-]{1,128}$")
_MUTATION_METHODS = {"POST", "PUT", "PATCH"}
_EXEMPT_SUFFIXES = {"/org/login", "/org/change-password", "/files/upload"}
_TTL_HOURS = 24
_MAX_CACHED_BODY_BYTES = 2_000_000


@dataclass(frozen=True)
class _ClaimResult:
    state: str  # "acquired" | "replay" | "mismatch" | "in_progress"
    record_id: int | None = None
    status_code: int | None = None
    response_body: str | None = None


def _canonical_api_path(path: str) -> str:
    if path.startswith("/api/v1/"):
        return path
    if path.startswith("/api/"):
        return "/api/v1/" + path[len("/api/"):]
    return path


def _is_exempt_path(path: str) -> bool:
    canonical = _canonical_api_path(path)
    return any(canonical == f"/api/v1{s}" for s in _EXEMPT_SUFFIXES)


def _extract_authenticated_user_id(scope: Scope) -> int | None:
    headers = {k.lower(): v for (k, v) in (scope.get("headers") or ())}
    auth_raw = headers.get(b"authorization", b"").decode("latin-1").strip()
    if not auth_raw.lower().startswith("bearer "):
        return None
    token = auth_raw[7:].strip()
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        return int(payload["sub"])
    except Exception:
        return None


def _claim_idempotency_slot(user_id: int, method: str, path: str, key: str, req_hash: str) -> _ClaimResult:
    now = datetime.utcnow()
    expires_at = now + timedelta(hours=_TTL_HOURS)
    db = SessionLocal()
    try:
        db.execute(
            text(
                """
                DELETE FROM idempotency_record
                WHERE user_id = :user_id AND method = :method AND path = :path
                  AND idempotency_key = :key AND expires_at_utc < :now
                """
            ),
            {"user_id": user_id, "method": method, "path": path[:255], "key": key, "now": now},
        )
        inserted = db.execute(
            text(
                """
                INSERT INTO idempotency_record (
                    user_id, method, path, idempotency_key, request_hash,
                    in_progress, created_at_utc, expires_at_utc
                )
                VALUES (:user_id, :method, :path, :key, :req_hash, true, :now, :expires_at)
                ON CONFLICT (user_id, method, path, idempotency_key) DO NOTHING
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "method": method,
                "path": path[:255],
                "key": key,
                "req_hash": req_hash,
                "now": now,
                "expires_at": expires_at,
            },
        ).scalar_one_or_none()
        if inserted is not None:
            db.commit()
            return _ClaimResult(state="acquired", record_id=int(inserted))

        existing = db.execute(
            text(
                """
                SELECT id, request_hash, status_code, response_body, in_progress
                FROM idempotency_record
                WHERE user_id = :user_id AND method = :method AND path = :path AND idempotency_key = :key
                """
            ),
            {"user_id": user_id, "method": method, "path": path[:255], "key": key},
        ).one()
        db.commit()
        if existing.request_hash != req_hash:
            return _ClaimResult(state="mismatch")
        if existing.in_progress:
            return _ClaimResult(state="in_progress")
        return _ClaimResult(
            state="replay",
            record_id=int(existing.id),
            status_code=int(existing.status_code or 200),
            response_body=existing.response_body or "{}",
        )
    finally:
        db.close()


def _finalize_idempotency_slot(record_id: int, status_code: int, body_bytes: bytes) -> None:
    db = SessionLocal()
    try:
        if 200 <= status_code < 300 and len(body_bytes) <= _MAX_CACHED_BODY_BYTES:
            db.execute(
                text(
                    """
                    UPDATE idempotency_record
                    SET in_progress = false, status_code = :status_code, response_body = :body
                    WHERE id = :record_id
                    """
                ),
                {
                    "record_id": record_id,
                    "status_code": status_code,
                    "body": body_bytes.decode("utf-8", errors="replace"),
                },
            )
        else:
            db.execute(text("DELETE FROM idempotency_record WHERE id = :record_id"), {"record_id": record_id})
        db.commit()
    finally:
        db.close()


def _release_idempotency_slot(record_id: int) -> None:
    db = SessionLocal()
    try:
        db.execute(text("DELETE FROM idempotency_record WHERE id = :record_id"), {"record_id": record_id})
        db.commit()
    finally:
        db.close()


async def _send_json(send: Send, status_code: int, body_bytes: bytes, extra_headers: list[tuple[bytes, bytes]] | None = None) -> None:
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body_bytes)).encode("latin-1")),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body_bytes, "more_body": False})


class IdempotencyMiddleware:
    """Enforces atomic PostgreSQL Idempotency-Key deduplication on authenticated mutations."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        path = scope.get("path", "/")
        if method not in _MUTATION_METHODS or _is_exempt_path(path):
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for (k, v) in (scope.get("headers") or ())}
        key_raw = headers.get(b"idempotency-key")
        if not key_raw:
            if settings.REQUIRE_IDEMPOTENCY_KEYS:
                msg = json.dumps({"detail": "Idempotency-Key header is required for mutation requests."}).encode("utf-8")
                await _send_json(send, 400, msg)
                return
            await self.app(scope, receive, send)
            return

        idem_key = key_raw.decode("latin-1").strip()
        if not _VALID_KEY_RE.match(idem_key):
            msg = json.dumps({"detail": "Invalid Idempotency-Key header format."}).encode("utf-8")
            await _send_json(send, 400, msg)
            return

        user_id = _extract_authenticated_user_id(scope)
        if user_id is None:
            # Let downstream authentication return standard 401
            await self.app(scope, receive, send)
            return

        max_bytes = settings.MAX_JSON_BODY_MB * 1024 * 1024
        disconnected = False
        cached_body = scope.get("_abc_cached_body")
        if cached_body is not None:
            full_body = bytes(cached_body)
        elif scope.get("_abc_body_consumed"):
            err = json.dumps({"detail": "Request body stream has already been consumed."}).encode("utf-8")
            await _send_json(send, 500, err)
            return
        else:
            chunks: list[bytes] = []
            total_bytes = 0
            body_complete = False
            while True:
                msg = await receive()
                if msg["type"] == "http.request":
                    chunk = msg.get("body", b"")
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        err = json.dumps(
                            {"detail": f"Request body exceeds {settings.MAX_JSON_BODY_MB} MB limit."}
                        ).encode("utf-8")
                        await _send_json(send, 413, err)
                        return
                    chunks.append(chunk)
                    if not msg.get("more_body", False):
                        body_complete = True
                        break
                elif msg["type"] == "http.disconnect":
                    disconnected = True
                    break
            if disconnected and not body_complete:
                return
            full_body = b"".join(chunks)
            scope["_abc_body_consumed"] = True
            scope["_abc_cached_body"] = full_body

        req_hash = hashlib.sha256(full_body).hexdigest()
        canonical_path = _canonical_api_path(path)

        claim = await anyio.to_thread.run_sync(
            _claim_idempotency_slot, user_id, method, canonical_path, idem_key, req_hash
        )
        if claim.state == "mismatch":
            err = json.dumps({"detail": "Idempotency-Key reused with a different request payload."}).encode("utf-8")
            await _send_json(send, 422, err)
            return
        if claim.state == "in_progress":
            err = json.dumps({"detail": "A request with this Idempotency-Key is currently in progress."}).encode("utf-8")
            await _send_json(send, 409, err)
            return
        if claim.state == "replay":
            replayed_bytes = (claim.response_body or "{}").encode("utf-8")
            await _send_json(
                send,
                claim.status_code or 200,
                replayed_bytes,
                extra_headers=[(b"x-idempotent-replayed", b"true")],
            )
            return

        body_sent = False

        async def replay_receive() -> Message:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            if disconnected:
                return {"type": "http.disconnect"}
            return await receive()

        resp_start: Message | None = None
        resp_chunks: list[bytes] = []

        async def capture_send(message: Message) -> None:
            nonlocal resp_start
            if message["type"] == "http.response.start":
                resp_start = message
            elif message["type"] == "http.response.body":
                resp_chunks.append(message.get("body", b""))
                if not message.get("more_body", False) and resp_start is not None:
                    status_code = int(resp_start["status"])
                    body_out = b"".join(resp_chunks)
                    assert claim.record_id is not None
                    await anyio.to_thread.run_sync(_finalize_idempotency_slot, claim.record_id, status_code, body_out)
                    await send(resp_start)
                    await send({"type": "http.response.body", "body": body_out, "more_body": False})

        try:
            await self.app(scope, replay_receive, capture_send)
        except Exception:
            if claim.record_id is not None:
                await anyio.to_thread.run_sync(_release_idempotency_slot, claim.record_id)
            raise
