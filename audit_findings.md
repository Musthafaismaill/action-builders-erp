# Action Builders ERP - Principal Engineer Audit

**Scope**: Complete codebase review for production launch readiness
**Date**: 2026-12-01
**Model**: claude-opus-4-5

---

## CRITICAL Severity Findings

### 1. JWT_SECRET placeholder defaults silently in development
**File**: `backend/app/config.py:25`, `backend/app/config.py:68-70`
**Line**: `JWT_SECRET: str = ""` (default), `self.JWT_SECRET = secrets.token_urlsafe(48)` (dev fallback)

**Problem**: The `Settings` model defaults `JWT_SECRET` to an empty string. The `_is_weak_or_placeholder_secret` validator only runs in production/staging environments. In development, an empty JWT_SECRET causes a per-process ephemeral key to be generated via `secrets.token_urlsafe(48)`. This means every app restart invalidates all existing JWT tokens — a critical operational issue that goes unnoticed because the validator skips it in development mode.

**Impact**: Token invalidation on every deployment/restart; users forced to re-authenticate unpredictably.

**Fix**: Require `JWT_SECRET` via `.env` in all environments. Remove the ephemeral fallback. Enforce via CI gate that `JWT_SECRET` is set and 32+ characters before allowing any non-deployment env.

---

### 2. Default admin password "Admin@123" ships in codebase
**File**: `backend/app/config.py:34`, `backend/app/config.py:80-81`
**Line**: `INITIAL_ADMIN_PASSWORD: str = "Admin@123"`

**Problem**: The initial admin password defaults to "Admin@123", a well-known weak password. The `validate_production_safety()` method only raises `RuntimeError` for this in production/staging. In development or testing, the default is used as-is. If an operator deploys without overriding this via `.env`, the production safety check catches it — but development deployments may silently use the default.

**Impact**: Credential stuffing attacks; default credentials in any non-prod environment that leaks to production.

**Fix**: Remove the default entirely. Make `INITIAL_ADMIN_PASSWORD` required env var. Add pre-commit hook that flags any occurrence of "Admin@123" or "change-me" in config.

---

### 3. Idempotency middleware reads full body before downstream processing
**File**: `backend/app/middleware/idempotency.py:205-215`
**Lines**: 205-215 (body consumption loop)

**Problem**: The `IdempotencyMiddleware.__call__` reads the entire HTTP request body into memory (`chunks: list[bytes] = []` then `full_body = b"".join(chunks)`) before the downstream FastAPI app ever processes it. In ASGI, the `receive` scope is a single-use stream — if FastAPI's internal parsing also tries to read the body, or if the body is consumed by middleware further down the stack, this creates a body consumption race. The middleware assumes sole ownership of the receive stream, which is not guaranteed in all deployment configurations.

**Impact**: Body consumption errors; 500 errors or corrupted request data when multiple components attempt to read the same stream.

**Fix**: Either (a) don't read the body in the idempotency middleware — instead hash it inline during the app's natural processing flow, or (b) use `anyio.Buffer` with explicit `send`/`receive` wrapping that guarantees single-consumer semantics. At minimum, add a guard that raises 503 if the body has already been partially consumed.

---

### 4. Rate limiter exempt paths may not match routed paths
**File**: `backend/app/services/rate_limit.py:72-89`
**Lines**: 75-84 (exempt path set)

**Problem**: The `resolve_tier_and_limit` function checks for exempt paths including `/api/health`, `/api/v1/health`, `/metrics`, `/docs`, `/openapi.json`. These are checked against `scope.get("path", "/")` which is the raw path from the ASGI scope. However, the actual routed paths depend on how the routers are mounted — `/api/v1/health/ready` would have path `/api/v1/health/ready`, which IS in the exempt set. But if there's any path normalization, subpath routing, or if health checks are accessed through a different entry point, the rate limiter could either incorrectly apply limits to health endpoints or incorrectly bypass limits on other endpoints.

**Impact**: Rate limits applied to health checks (causing false 429s during load/attacks) or rate limits bypassed on sensitive endpoints.

**Fix**: Make the exempt path check relative to the mounted router prefix. Add test cases that verify `/api/v1/health/ready`, `/api/health/ready`, and `/health/ready` all correctly bypass rate limiting. Consider using `path.startswith()` patterns instead of exact matches where appropriate.

---

### 5. Inconsistent project access enforcement across routers
**File**: `backend/app/routers/files.py:39`, `backend/app/routers/files.py:94`, `backend/app/services/workflow.py:92-108`
**Lines**: files.py:39 (upload), files.py:94 (download), workflow.py:92-108 (access checker)

**Problem**: The `ensure_project_access` and `ensure_project_editable` functions in `services/workflow.py` properly enforce that users can only operate on projects they're assigned to. However, the `files.py` router calls `ensure_project_editable` for uploads (line 39) but the download endpoint (line 89-94) only calls `ensure_project_access` conditionally (`if att.project_id is not None`). Some project-scoped attachments have `project_id = None` (general attachments), which bypasses the access check entirely. Additionally, other routers (stage1_2.py, stage3_4.py, stage5_6.py) may have similar gaps.

**Impact**: Unauthorized users can upload/download attachments to projects they don't belong to; data exfiltration via general-purpose attachments.

**Fix**: Ensure every project-scoped endpoint calls `ensure_project_access` or `ensure_project_editable`. Add a dependency or middleware that automatically validates project access for all `/api/v1/*` and `/api/*` routes. Add unit tests that verify access denial for users not assigned to a project.

---

## HIGH Severity Findings

### 6. Login rate limit asymmetry enables IP/email bypass
**File**: `backend/app/services/auth.py:119-157`
**Lines**: 119-157 (`check_login_rate_limit`, `record_login_failure`, `_bump_bucket`)

**Problem**: The login rate limiting uses dual keys: `ip_email:{ip}:{email}` (strict, 5 attempts/5min) and `ip:{ip}` (lenient, 5 attempts/5min but IP limit is 4x = 20 attempts). An attacker can bypass per-email rate limiting by routing requests through different IPs, and bypass IP-based limits by using different emails from the same IP. The asymmetry (IP limit is 4x email limit) creates an exploit surface where the combined key is stricter than the IP-only key, encouraging attackers to split requests across IPs.

**Impact**: Brute-force attacks on login endpoints can bypass rate limits by simple IP or email rotation.

**Fix (refined)**: Keep `ip_email` at 5/5m and `ip` at 20/5m — lowering the IP bucket would lock out an entire office behind one NAT after a single user mistypes their password 5 times. Add a third `email:{email}` bucket (e.g., 10–15 failures per 15m) to stop distributed IP-rotation brute force without breaking legitimate office NAT. Add a test that verifies lockout works across IP changes and email rotation.

---

### 7. Bearer token extraction in observability middleware fails silently
**File**: `backend/app/services/audit.py:42-52`, `backend/app/middleware/observability.py:57`
**Lines**: audit.py:42-52 (`_extract_authenticated_user_id`), observability.py:57 (`"request_id": getattr(record, "request_id", request_id_ctx.get())`)

**Problem**: The `_extract_authenticated_user_id` function in `audit.py` decodes the JWT from scope headers to extract `user_id`. If the JWT is malformed, expired, or missing, it returns `None`. The observability middleware then uses `request_id_ctx.get()` as the fallback for `request_id`, but there's no equivalent fallback for `user_id` — it stays `None`. This means audit logs and structured JSON logs will have `user_id: null` for any request where the JWT extraction fails, losing valuable correlation data.

**Impact**: Incomplete audit trails; inability to correlate events by user in security investigations.

**Fix (refined)**: Never trust `X-User-ID` or any request header for identity — an attacker can spoof another user's ID in audit/JSON logs. Set `user_id_ctx` strictly inside `get_current_user` after JWT verification succeeds, and log `"anonymous"` (or `None`) for unauthenticated/invalid requests. Do not add header-based fallbacks for user identity.

---

### 8. MetricsRegistry threading.Lock insufficient for multi-worker deployments
**File**: `backend/app/middleware/observability.py:89-93`, `backend/app/middleware/observability.py:115-120`
**Lines**: 89-93 (`self._lock = threading.Lock()`), 115-120 (render_prometheus locked section)

**Problem**: The `MetricsRegistry` uses `self._lock = threading.Lock()` for all dictionary operations (`_req_counts`, `_dur_sums`, `_dur_counts`, `_dur_buckets`). In an async environment with `anyio.to_thread.run_sync` or uvicorn running with `--workers`, `threading.Lock` only provides safety within a single OS thread. It does NOT provide cross-process safety. Two different worker processes can both read `self._req_counts`, increment their local copies, and write back — losing each other's increments. The Prometheus render will show under-counted metrics.

**Impact**: Inaccurate Prometheus metrics; monitoring alerts may not fire; inability to trust traffic counts during strix pentest.

**Fix**: Switch to PostgreSQL-backed counters (using the existing `api_rate_limit` table pattern) or use `asyncio.Lock()` if single-process async is guaranteed. For multi-worker deployments, use a Redis or PostgreSQL-based metrics collector. At minimum, add `asyncio.Lock()` as the default and document that `--workers` mode requires external metric storage.

---

### 9. JsonLogFormatter bearer token regex may miss token formats
**File**: `backend/app/middleware/observability.py:19`
**Line**: 19 (`_BEARER_TOKEN_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-=]+", re.IGNORECASE)`)

**Problem**: This regex assumes JWT tokens have exactly 3 dot-separated segments (header.payload.signature). Some JWT implementations use 2 segments (JWS compact serialization without encryption) or 5+ segments (some experimental formats). The regex `[A-Za-z0-9\-_=]+` also doesn't cover all base64url characters (missing `~` and some others, though base64url standard is `A-Za-z0-9_-=`). If a token uses a different format, the redaction fails and actual bearer tokens leak into structured JSON logs.

**Impact**: Bearer tokens, session secrets, or API keys accidentally recorded in application logs — direct security credential leakage.

**Fix**: Use a more permissive regex that captures any Bearer token string up to the next whitespace or end of line: `re.compile(r"Bearer\s+[^\s]+", re.IGNORECASE)`. Then post-process the captured token to redact it if it matches a JWT pattern. Or use a JWT-specific library to decode and re-encode tokens in the log formatter.

---

### 10. Path normalization regex limited to numeric dynamic segments
**File**: `backend/app/middleware/observability.py:18`, `backend/app/middleware/observability.py:32-38`
**Lines**: 18 (`_DYNAMIC_SEGMENT_RE`), 32-38 (`_normalize_path`)

**Problem**: The `_DYNAMIC_SEGMENT_RE` only matches numeric path segments (e.g., `/123`, `/42`). Paths with alphanumeric identifiers like `/project/abc-123`, `/user/john_doe`, or `/vendor/emirates-steel` won't have their dynamic segments normalized to `/{id}`. This means:
- Metric keys like `http_requests_total{method="POST",path="/project/abc-123",status="200"}` and `http_requests_total{method="POST",path="/project/def-456",status="200"}` are treated as separate endpoints
- Histogram buckets are split across non-normalized paths, making latency analysis inaccurate
- Rate limiting counters are fragmented

**Impact**: Inaccurate Prometheus metrics; broken latency dashboards; fragmented rate limit counters.

**Fix (refined)**: Do not replace `/\d+` with `/[^/]+?(?=/|$)` — that collapses `/api/v1/projects/123` into `/{id}/{id}/{id}/{id}`, destroying metric granularity. The primary fix is already correct: `_normalize_path` uses FastAPI's `route.path` when a route is matched (returning templates like `/api/v1/projects/{project_id}`). Only unmatched paths (404s) fall through to the regex. For that fallback, use a conservative pattern matching only ID-like segments (alphanumeric/hyphen/underscore, 3+ chars, excluding common path constants like `api`, `v1`, `health`, `metrics`, `docs`, `openapi`) — e.g., `/(?!(api|v1|health|metrics|docs|openapi)/?)[A-Za-z0-9_-]{3,}(?=/|$)`. This normalizes `/project/abc-123` to `/project/{id}` without collapsing route constants.

---

### 11. Idempotency key validation regex too restrictive
**File**: `backend/app/services/audit.py:14`
**Line**: 14 (`_VALID_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")`)

**Problem**: The idempotency key regex allows alphanumeric, dot, underscore, colon, and hyphen. Some systems use UUIDs (with dashes), some use opaque base64 strings, some use custom formats. The regex is restrictive enough that legitimate idempotency keys could be rejected with a 400 error, forcing users to re-submit requests. Conversely, keys with special characters not in the regex could cause database query issues (SQL injection via the key parameter, though parameterized queries mitigate this).

**Impact**: Legitimate idempotency keys rejected (user experience failure); potential key format edge cases cause 500 errors.

**Fix**: Broaden the regex to accept common idempotency key formats including UUIDs: `re.compile(r"^[A-Za-z0-9._-]{1,128}$")`. Or better yet, accept any non-empty string up to 128 chars: `re.compile(r"^.{1,128}$")` and validate database storage separately. Add test cases with UUIDv4 keys, numeric keys, and alphanumeric keys.

---

## Production Gaps (Before Strix Dynamic Pentest)

### Top 5 Fixes Before Running Dynamic Pentest with Strix

1. **Set JWT_SECRET via environment variable and remove per-process fallback** — Critical that the production JWT secret is a single, stable 32+ character secret. The current code generates a new one on each restart in development, and the placeholder check only runs in prod/staging. Fix: make `JWT_SECRET` a required env var with no default, add CI validation.

2. **Change INITIAL_ADMIN_PASSWORD from "Admin@123" to a strong random value** — The default admin password is a known credential. The production safety check catches it, but only in prod/staging. Fix: remove the default, make it required env var, add pre-commit hook.

3. **Add consistent project access enforcement across all routers** — Unscoped access to project resources is an injection vector. Ensure every project-scoped endpoint calls `ensure_project_access` or `ensure_project_editable`. Add automated test coverage that verifies 403 for unauthorized project access.

4. **Fix rate limiter exempt path matching to use startswith patterns** — Ensure health check endpoints and metrics endpoint always bypass rate limits regardless of path variations. The current exact-match approach creates blind spots. Fix: replace with `path.startswith()` patterns, add test suite.

5. **Switch MetricsRegistry to process-safe metrics or PostgreSQL-backed counters** — The current `threading.Lock` produces silently corrupted metrics in multi-worker deployments. During strix pentest with concurrent processes, request counts and latency histograms will be inaccurate. Fix: use Redis, PostgreSQL, or at minimum `asyncio.Lock()` with clear documentation about single-process limitation.

---

## Summary

The Action Builders ERP codebase shows solid engineering fundamentals: PBKDF2 password hashing, multi-tenant architecture with proper RBAC, structured JSON logging, Prometheus metrics, approval workflow with segregation of duties, and defense-in-depth middleware stacking. However, several critical production-readiness gaps exist that would be exploited during a dynamic pentest:

- **Credential management**: Default admin password and unset JWT_SECRET are the highest-risk issues
- **Metric accuracy**: Thread-locked in-memory counters won't survive multi-worker deployment
- **Input validation edge cases**: Idempotency key regex, path normalization, and bearer token redaction have format gaps
- **Access control consistency**: Project access not uniformly enforced across all API surfaces

The top 5 fixes above, if addressed before running strix, will eliminate the most critical attack surfaces and ensure the metrics and authentication posture are reliable for pentest evaluation.

---
*End of audit report*