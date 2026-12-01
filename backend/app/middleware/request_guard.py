import json
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

MAX_QUERY_STRING_BYTES = 2048
_BODY_METHODS = {"POST", "PUT", "PATCH"}
_UPLOAD_PATHS = {"/api/files/upload", "/api/v1/files/upload"}


class _PayloadTooLarge(Exception):
    pass


async def _send_json_error(send: Send, status_code: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("latin-1")),
                (b"x-content-type-options", b"nosniff"),
                (b"x-frame-options", b"DENY"),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body, "more_body": False})


class RequestValidationMiddleware:
    """App-layer validation for query bounds, body size caps, Content-Type, and security headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        query_bytes = scope.get("query_string") or b""
        if len(query_bytes) > MAX_QUERY_STRING_BYTES:
            await _send_json_error(send, 414, f"Query string exceeds {MAX_QUERY_STRING_BYTES} byte limit.")
            return

        path = scope.get("path", "/")
        method = (scope.get("method") or "GET").upper()
        headers = {k.lower(): v for (k, v) in (scope.get("headers") or ())}

        is_upload = path in _UPLOAD_PATHS
        max_bytes = (settings.MAX_UPLOAD_MB if is_upload else settings.MAX_JSON_BODY_MB) * 1024 * 1024
        if is_upload:
            # Allow multipart boundary overhead (~64 KB) beyond MAX_UPLOAD_MB payload size
            max_bytes += 65536

        content_length_raw = headers.get(b"content-length")
        content_length: int | None = None
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw.decode("latin-1").strip())
                if content_length < 0:
                    raise ValueError
            except ValueError:
                await _send_json_error(send, 400, "Invalid Content-Length header.")
                return
            if content_length > max_bytes:
                limit_mb = settings.MAX_UPLOAD_MB if is_upload else settings.MAX_JSON_BODY_MB
                await _send_json_error(send, 413, f"Request body exceeds {limit_mb} MB limit.")
                return

        has_chunked = b"chunked" in headers.get(b"transfer-encoding", b"").lower()
        expects_body = (content_length is not None and content_length > 0) or has_chunked
        if method in _BODY_METHODS and expects_body:
            content_type = headers.get(b"content-type", b"").decode("latin-1").lower()
            if is_upload:
                if not content_type.startswith("multipart/form-data"):
                    await _send_json_error(send, 415, "Unsupported Content-Type. Expected multipart/form-data.")
                    return
            else:
                media_type = content_type.split(";", 1)[0].strip()
                if media_type != "application/json":
                    await _send_json_error(send, 415, "Unsupported Content-Type. Expected application/json.")
                    return

        received_bytes = 0

        async def guarded_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                received_bytes += len(chunk)
                if received_bytes > max_bytes:
                    raise _PayloadTooLarge
            return message

        is_api = path.startswith("/api")
        is_legacy_api = path.startswith("/api/") and not path.startswith("/api/v1/")

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers") or ())
                existing_keys = {k.lower() for (k, _) in raw_headers}
                if b"x-content-type-options" not in existing_keys:
                    raw_headers.append((b"x-content-type-options", b"nosniff"))
                if b"x-frame-options" not in existing_keys:
                    raw_headers.append((b"x-frame-options", b"DENY"))
                if b"referrer-policy" not in existing_keys:
                    raw_headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                if is_api and b"cache-control" not in existing_keys:
                    raw_headers.append((b"cache-control", b"no-store"))
                if is_legacy_api:
                    if b"deprecation" not in existing_keys:
                        raw_headers.append((b"deprecation", b"true"))
                    if b"link" not in existing_keys:
                        successor = "/api/v1/" + path[len("/api/"):]
                        raw_headers.append((b"link", f'<{successor}>; rel="successor-version"'.encode("latin-1")))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, guarded_receive, send_with_security_headers)
        except _PayloadTooLarge:
            limit_mb = settings.MAX_UPLOAD_MB if is_upload else settings.MAX_JSON_BODY_MB
            await _send_json_error(send, 413, f"Request body exceeds {limit_mb} MB limit.")
