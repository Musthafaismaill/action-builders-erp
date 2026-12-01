import json
import anyio
import jwt
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.services.rate_limit import consume_rate_limit_slot, resolve_tier_and_limit


def _extract_subject_key(scope: Scope) -> str:
    headers = {k.lower(): v for (k, v) in (scope.get("headers") or ())}
    auth_raw = headers.get(b"authorization", b"").decode("latin-1").strip()
    if auth_raw.lower().startswith("bearer "):
        token = auth_raw[7:].strip()
        try:
            payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
            sub = payload.get("sub")
            if sub:
                return f"u:{sub}"
        except Exception:
            pass
    xff = headers.get(b"x-forwarded-for", b"").decode("latin-1").strip()
    if xff:
        return f"ip:{xff.split(',')[0].strip()}"
    client = scope.get("client")
    return f"ip:{client[0] if client else 'unknown'}"


class RateLimitMiddleware:
    """Global multi-worker PostgreSQL rate limiter across read, write, and upload tiers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not settings.RATE_LIMIT_ENABLED:
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        path = scope.get("path", "/")
        tier_cfg = resolve_tier_and_limit(method, path)
        if not tier_cfg:
            await self.app(scope, receive, send)
            return

        tier, limit = tier_cfg
        subject = _extract_subject_key(scope)
        bucket_key = f"{tier}:{subject}"
        result = await anyio.to_thread.run_sync(
            consume_rate_limit_slot,
            bucket_key,
            tier,
            limit,
            settings.RATE_LIMIT_WINDOW_SECONDS,
        )

        rl_headers = [
            (b"x-ratelimit-limit", str(result.limit).encode("latin-1")),
            (b"x-ratelimit-remaining", str(result.remaining).encode("latin-1")),
            (b"x-ratelimit-reset", str(result.reset_epoch).encode("latin-1")),
        ]

        if not result.allowed:
            body = json.dumps(
                {"detail": f"Rate limit exceeded for {result.tier} operations. Try again in {result.retry_after}s."}
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("latin-1")),
                        (b"retry-after", str(result.retry_after).encode("latin-1")),
                        *rl_headers,
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body, "more_body": False})
            return

        async def send_with_rate_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or ())
                headers.extend(rl_headers)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_rate_headers)
