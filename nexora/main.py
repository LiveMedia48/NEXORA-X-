"""NEXORA-X FastAPI entry point and security boundary."""
import hmac
import json
import ipaddress
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse
from collections import deque
from threading import Lock
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from nexora.observability import request_metrics

from nexora import __version__
from nexora.config import settings
from nexora.security.vault import load_vault_secrets
from nexora.security.zero_trust import ZeroTrustEngine

# Load optional centralized credentials before importing modules that capture settings.
load_vault_secrets(settings)
from nexora.technology_catalog import list_capabilities
from nexora.storage.sqlite import store
from nexora.agents.runtime import queue_store
from nexora.security.identity import identity_store
from nexora.storage.tenancy import set_current_workspace, reset_current_workspace

_REQUEST_BUCKETS: dict[str, deque[float]] = {}
_REQUEST_BUCKETS_LOCK = Lock()
_REDIS_CLIENT = None
_REDIS_CLIENT_LOCK = Lock()

_RATE_LIMIT_LUA = """
local clock = redis.call('TIME')
local now = (tonumber(clock[1]) * 1000) + math.floor(tonumber(clock[2]) / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
local count = redis.call('ZCARD', KEYS[1])
if count >= tonumber(ARGV[3]) then
    redis.call('PEXPIRE', KEYS[1], window)
    return 1
end
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('PEXPIRE', KEYS[1], window)
return 0
"""


def _redis_rate_limited(client_ip: str) -> bool:
    global _REDIS_CLIENT
    if _REDIS_CLIENT is None:
        with _REDIS_CLIENT_LOCK:
            if _REDIS_CLIENT is None:
                import redis
                _REDIS_CLIENT = redis.Redis.from_url(
                    settings.redis_url, socket_connect_timeout=1,
                    socket_timeout=1, health_check_interval=30,
                    decode_responses=True,
                )
    limited = _REDIS_CLIENT.eval(
        _RATE_LIMIT_LUA, 1, f"nexora:rate-limit:{client_ip}",
        60_000, uuid.uuid4().hex, settings.api_rate_limit_per_minute,
    )
    return bool(int(limited))


def _rate_limited(client_ip: str, now: float | None = None) -> bool:
    if settings.redis_url:
        return _redis_rate_limited(client_ip)
    current = time.monotonic() if now is None else now
    cutoff = current - 60.0
    with _REQUEST_BUCKETS_LOCK:
        bucket = _REQUEST_BUCKETS.setdefault(client_ip, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= settings.api_rate_limit_per_minute:
            return True
        bucket.append(current)
        if len(_REQUEST_BUCKETS) > 4096:
            expired = [key for key, values in _REQUEST_BUCKETS.items()
                       if not values or values[-1] <= cutoff]
            for key in expired:
                _REQUEST_BUCKETS.pop(key, None)
            while len(_REQUEST_BUCKETS) > 4096:
                _REQUEST_BUCKETS.pop(next(iter(_REQUEST_BUCKETS)))
        return False


def _is_trusted_proxy(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
        return any(ip in ipaddress.ip_network(item, strict=False) for item in settings.trusted_proxy_ips)
    except ValueError:
        return False


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    if not settings.trusted_proxy_ips or not _is_trusted_proxy(peer):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    try:
        chain = [str(ipaddress.ip_address(item.strip())) for item in forwarded.split(",") if item.strip()]
    except ValueError:
        return peer
    hops = chain + [peer]
    index = len(hops) - 1
    while index > 0 and _is_trusted_proxy(hops[index]):
        index -= 1
    return hops[index]


def _verified_client_certificate_fingerprint(request: Request) -> str | None:
    """Accept certificate identity only from an explicitly trusted, authenticated proxy."""
    peer = request.client.host if request.client else ""
    if not peer or not settings.trusted_proxy_ips or not _is_trusted_proxy(peer):
        return None
    expected = (settings.mtls_proxy_token.get_secret_value()
                if settings.mtls_proxy_token else "")
    supplied = request.headers.get("x-nexora-proxy-auth", "")
    if not expected or not supplied or not hmac.compare_digest(
            supplied.encode("utf-8"), expected.encode("utf-8")):
        return None
    fingerprint = request.headers.get("x-nexora-client-cert-sha256", "")
    try:
        return ZeroTrustEngine.normalize_fingerprint(fingerprint)
    except ValueError:
        return None


def _security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    return response


def validate_startup_security() -> None:
    production = settings.app_env.lower() == "production"
    if production and not settings.api_access_token:
        raise RuntimeError("API_ACCESS_TOKEN must be configured when APP_ENV=production")
    if settings.zero_trust_enforce_mtls:
        if not settings.trusted_proxy_ips:
            raise RuntimeError("NEXORA_ZERO_TRUST_ENFORCE_MTLS requires TRUSTED_PROXY_IPS")
        if not settings.mtls_proxy_token or len(settings.mtls_proxy_token.get_secret_value()) < 32:
            raise RuntimeError("NEXORA_MTLS_PROXY_TOKEN must contain at least 32 characters")
        try:
            for network in settings.trusted_proxy_ips:
                ipaddress.ip_network(network, strict=False)
        except ValueError as exc:
            raise RuntimeError("TRUSTED_PROXY_IPS must contain valid IP addresses or CIDR networks") from exc
    if settings.scim_token:
        if len(settings.scim_token.get_secret_value()) < 32:
            raise RuntimeError("SCIM_TOKEN must contain at least 32 characters")
        if identity_store.get_workspace(settings.scim_workspace_id) is None:
            raise RuntimeError("SCIM_WORKSPACE_ID must reference an existing workspace")
    role_mapping = settings.scim_role_mapping_data()
    if role_mapping and not settings.scim_token:
        raise RuntimeError("SCIM_ROLE_MAPPING requires SCIM_TOKEN")
    normalized_groups = [name.strip().casefold() for name in role_mapping]
    if any(not name for name in normalized_groups) or len(set(normalized_groups)) != len(normalized_groups):
        raise RuntimeError("SCIM_ROLE_MAPPING group names must be non-empty and unique ignoring case")
    if any(role not in {"viewer", "operator", "admin"} for role in role_mapping.values()):
        raise RuntimeError("SCIM_ROLE_MAPPING roles must be viewer, operator or admin")
    if settings.session_secret and len(settings.session_secret.get_secret_value()) < 32:
        raise RuntimeError("SESSION_SECRET must contain at least 32 characters")
    if settings.database_encryption_key and len(settings.database_encryption_key.get_secret_value()) < 32:
        raise RuntimeError("DATABASE_ENCRYPTION_KEY must contain at least 32 characters")
    saml_values = (settings.saml_idp_entity_id, settings.saml_idp_sso_url,
                   settings.saml_idp_x509_cert, settings.saml_sp_entity_id,
                   settings.saml_acs_url)
    if any(saml_values):
        from nexora.security.saml import validate_saml_settings
        validate_saml_settings()
    oidc_values = (settings.oidc_issuer, settings.oidc_client_id,
                   settings.oidc_client_secret, settings.oidc_redirect_uri)
    if any(oidc_values):
        if not all(oidc_values) or not settings.session_secret:
            raise RuntimeError("OIDC requires issuer, client ID, client secret, redirect URI and SESSION_SECRET")
        issuer = urlparse(settings.oidc_issuer or "")
        redirect = urlparse(settings.oidc_redirect_uri or "")
        if (issuer.scheme not in {"https", "http"} or not issuer.hostname
                or issuer.username or issuer.password or issuer.query or issuer.fragment):
            raise RuntimeError("OIDC_ISSUER must be an absolute HTTP(S) URL without credentials or query")
        if (redirect.scheme not in {"https", "http"} or not redirect.hostname
                or redirect.username or redirect.password or redirect.query or redirect.fragment):
            raise RuntimeError("OIDC_REDIRECT_URI must be an absolute HTTP(S) URL without credentials or query")
        if production and (issuer.scheme != "https" or redirect.scheme != "https"):
            raise RuntimeError("OIDC issuer and redirect URI must use HTTPS in production")


validate_startup_security()

zero_trust_engine = ZeroTrustEngine(
    settings.zero_trust_database_path
    or str(Path(settings.database_path).with_name("nexora-zero-trust.db"))
)

from nexora.api.routes import router
from nexora.api.future import router as future_router
from nexora.api.platform import router as platform_router
from nexora.api.interoperability import router as interoperability_router
from nexora.api.approvals import router as approvals_router

def create_app() -> FastAPI:
    production = settings.app_env.lower() == "production"
    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Modular technology research foundation. Roadmap entries do not imply "
            "that external hardware or provider services are already connected."
        ),
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    if settings.session_secret:
        application.add_middleware(
            SessionMiddleware,
            secret_key=settings.session_secret.get_secret_value(),
            session_cookie="nexora_oidc_state",
            max_age=600,
            same_site="none" if production and settings.saml_idp_entity_id else "lax",
            https_only=production,
        )
    return application


app = create_app()


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(request: Request, exc: RequestValidationError):
    """Return safe validation details without echoing invalid/non-JSON input values."""
    details = [
        {
            "loc": list(error.get("loc", ())),
            "msg": str(error.get("msg", "Invalid request")),
            "type": str(error.get("type", "value_error")),
        }
        for error in exc.errors()
    ]
    return _security_headers(JSONResponse(status_code=422, content={"detail": details}))


@app.middleware("http")
async def protect_api(request: Request, call_next):
    """Authenticate API requests and enforce viewer/operator/admin roles."""
    if request.url.path.startswith("/api/"):
        started = time.perf_counter()
        client_ip = _client_ip(request)
        try:
            limited = _rate_limited(client_ip)
        except Exception:
            # Never silently downgrade a configured distributed limiter to per-process limits.
            request_metrics.observe(request.method, "__rate_limit_backend_unavailable__", 503,
                                    time.perf_counter() - started)
            return _security_headers(JSONResponse(
                status_code=503,
                content={"detail": "Rate-limit service temporarily unavailable"},
                headers={"Retry-After": "5"},
            ))
        if limited:
            response = JSONResponse(status_code=429, content={"detail": "API rate limit exceeded"},
                                     headers={"Retry-After": "60"})
            request_metrics.observe(request.method, "__rate_limited__", 429,
                                    time.perf_counter() - started)
            return _security_headers(response)

        path = request.url.path
        public_auth = path in {"/api/v1/auth/bootstrap", "/api/v1/auth/login", "/api/v1/auth/password-reset/request", "/api/v1/auth/password-reset/confirm", "/api/v1/auth/email-verification/request", "/api/v1/auth/email-verification/confirm", "/api/v1/auth/oidc/login", "/api/v1/auth/oidc/callback", "/api/v1/auth/saml/login", "/api/v1/auth/saml/acs", "/api/v1/auth/saml/metadata"}
        principal = None
        scim_path = path.startswith("/api/v1/scim/v2/")
        if scim_path:
            expected_scim = (settings.scim_token.get_secret_value()
                             if settings.scim_token else None)
            supplied = request.headers.get("authorization", "")
            token = supplied[7:] if supplied.startswith("Bearer ") else ""
            if not expected_scim:
                return _security_headers(JSONResponse(
                    status_code=503, content={"detail": "SCIM provisioning is not configured"}))
            if not token or not hmac.compare_digest(token.encode("utf-8"),
                                                   expected_scim.encode("utf-8")):
                return _security_headers(JSONResponse(
                    status_code=401, content={"detail": "Valid SCIM bearer token required"},
                    headers={"WWW-Authenticate": "Bearer"}))
            principal = {"user_id": "scim-service", "email": "scim-service",
                         "role": "admin", "workspace_id": settings.scim_workspace_id,
                         "auth_type": "scim"}
            request.state.principal = principal
        elif not public_auth:
            supplied = request.headers.get("authorization", "")
            token = supplied[7:] if supplied.startswith("Bearer ") else ""
            expected = settings.api_access_token
            if expected and token and hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8")):
                principal = {"user_id": "system", "email": "system", "role": "admin",
                             "auth_type": "master"}
            elif token:
                principal = identity_store.authenticate(token)
                if principal is None:
                    request_metrics.observe(request.method, "__unauthorized__", 401,
                                            time.perf_counter() - started)
                    return _security_headers(JSONResponse(
                        status_code=401, content={"detail": "Valid bearer token required"},
                        headers={"WWW-Authenticate": "Bearer"}))
            elif expected or settings.app_env.lower() == "production":
                request_metrics.observe(request.method, "__unauthorized__", 401,
                                        time.perf_counter() - started)
                return _security_headers(JSONResponse(
                    status_code=401, content={"detail": "Valid bearer token required"},
                    headers={"WWW-Authenticate": "Bearer"}))
            else:
                # Development mode is intended for localhost; keep the original
                # unauthenticated developer workflow while production is protected.
                principal = {"user_id": "developer", "email": "local", "role": "admin",
                             "auth_type": "development"}

            request.state.principal = principal
            role = principal["role"]
            if ((path == "/api/v1/ai/providers/probe" and request.method == "POST")
                    or (path.startswith("/api/v1/auth/users") and request.method not in {"GET", "HEAD", "OPTIONS"})
            or (path.startswith("/api/v1/scim/v2/") and request.method in {"POST", "PUT", "PATCH", "DELETE"})
                    or (path == "/api/v1/workspaces" and request.method == "POST")
                    or (path == "/api/v1/ai/models" and request.method == "POST")
                    or (path == "/api/v1/technology/profiles" and request.method == "POST")
                    or (path.startswith("/api/v1/platform/research/claims/")
                        and path.endswith("/assess") and request.method == "POST")
                    or (path.startswith("/api/v1/ai/models/") and request.method == "PATCH")
                    or (path.startswith("/api/v1/ai/models/") and path.endswith("/lifecycle")
                        and request.method == "POST")):
                required_role = "admin"
            elif path == "/api/v1/auth/logout":
                required_role = "viewer"
            else:
                required_role = "viewer" if request.method in {"GET", "HEAD", "OPTIONS"} else "operator"
            rank = {"viewer": 0, "operator": 1, "admin": 2}
            if rank.get(role, -1) < rank[required_role]:
                return _security_headers(JSONResponse(
                    status_code=403, content={"detail": f"{required_role} role required"}))
    if (request.url.path.startswith("/api/") and settings.zero_trust_enforce_mtls
            and not public_auth):
        fingerprint = _verified_client_certificate_fingerprint(request)
        if fingerprint is None:
            return _security_headers(JSONResponse(
                status_code=401,
                content={"detail": "A verified device certificate from the trusted mTLS gateway is required"},
                headers={"WWW-Authenticate": "Mutual"}))
        principal = getattr(request.state, "principal", None)
        if not principal or principal.get("auth_type") not in {"session", "scim"}:
            return _security_headers(JSONResponse(
                status_code=401, content={"detail": "A device-bound user or SCIM service identity is required"}))
        device = zero_trust_engine.get_device_identity(fingerprint)
        workspace_id = principal.get("workspace_id", "default")
        if device is None or device["tenant_id"] != workspace_id:
            return _security_headers(JSONResponse(
                status_code=403, content={"detail": "Device is not enrolled for this workspace"}))
        scim_ephemeral_session_id = None
        if principal.get("auth_type") == "scim":
            scim_ephemeral_session_id = "scim:" + uuid.uuid4().hex
            expiry_epoch = time.time() + 120
            try:
                zero_trust_engine.register_session(
                    scim_ephemeral_session_id, str(principal["user_id"]),
                    workspace_id, device["device_id"], expiry_epoch)
            except (ValueError, PermissionError):
                return _security_headers(JSONResponse(
                    status_code=403, content={"detail": "SCIM service device session could not be established"}))
            principal["session_id"] = scim_ephemeral_session_id
            principal["expires_at"] = datetime.fromtimestamp(
                expiry_epoch, timezone.utc
            ).isoformat()
            request.state.principal = principal
        else:
            try:
                expires = datetime.fromisoformat(str(principal["expires_at"]).replace("Z", "+00:00"))
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=timezone.utc)
                expiry_epoch = expires.timestamp()
            except (KeyError, TypeError, ValueError, OverflowError):
                return _security_headers(JSONResponse(
                    status_code=401, content={"detail": "Invalid identity session expiry"}))
            if not zero_trust_engine.bind_session(
                    principal["session_id"], principal["user_id"], workspace_id,
                    device["device_id"], expiry_epoch):
                return _security_headers(JSONResponse(
                    status_code=403, content={"detail": "Device-bound session is revoked or invalid"}))
        privileged_operation = (
            (path == "/api/v1/ai/providers/probe" and request.method == "POST")
            or (path.startswith("/api/v1/auth/users") and request.method not in {"GET", "HEAD", "OPTIONS"})
            or (path == "/api/v1/workspaces" and request.method == "POST")
            or (path == "/api/v1/ai/models" and request.method == "POST")
            or (path == "/api/v1/technology/profiles" and request.method == "POST")
            or (path.startswith("/api/v1/platform/research/claims/")
                and path.endswith("/assess") and request.method == "POST")
            or (path.startswith("/api/v1/future/technologies/")
                and path.endswith("/transition") and request.method == "POST")
            or (path.startswith("/api/v1/platform/evolution/candidates/")
                and path.endswith("/transition") and request.method == "POST")
            or (path.startswith("/api/v1/ai/models/") and request.method == "PATCH")
            or (path.startswith("/api/v1/ai/models/") and path.endswith("/lifecycle")
                and request.method == "POST")
        )
        action = ("manage" if privileged_operation else
                  "read" if request.method in {"GET", "HEAD", "OPTIONS"} else "write")
        approval_granted = False
        if action == "manage":
            approval_id = request.headers.get("x-nexora-approval-id", "")
            can_execute_approval = (
                principal.get("auth_type") == "scim"
                or (principal.get("auth_type") == "session"
                    and principal.get("role") == "admin"
                    and principal.get("mfa_verified"))
            )
            if approval_id and can_execute_approval:
                raw_body = await request.body()
                async def replay_body():
                    nonlocal raw_body
                    if raw_body is not None:
                        current = raw_body
                        raw_body = None
                        return {"type": "http.request", "body": current, "more_body": False}
                    return {"type": "http.disconnect"}
                request._receive = replay_body
                try:
                    approval_payload = json.loads(raw_body or b"{}")
                    if isinstance(approval_payload, dict):
                        from nexora.api.approvals import approval_store
                        approval_granted = approval_store.consume(
                            approval_id,
                            executor_id=("scim-service" if principal.get("auth_type") == "scim"
                                         else str(principal["user_id"])),
                            tenant_id=workspace_id, method=request.method,
                            path=path, payload=approval_payload)
                except (ValueError, TypeError, UnicodeDecodeError):
                    approval_granted = False
        decision = zero_trust_engine.authorize(
            subject_id=principal["user_id"], tenant_id=workspace_id,
            role=principal["role"], session_id=principal["session_id"],
            device_id=device["device_id"], cert_sha256=fingerprint,
            resource_tenant_id=workspace_id, action=action,
            approval_granted=approval_granted)
        if not decision.allowed:
            if scim_ephemeral_session_id:
                zero_trust_engine.revoke_session(scim_ephemeral_session_id)
            return _security_headers(JSONResponse(
                status_code=403, content={"detail": "Zero-trust policy denied this request",
                                          "reason": decision.reason}))
        request.state.device_identity = device

    # Keep privileged-operation approvals active even when device-bound mTLS
    # is not enabled (for example, during local development or migration).
    if (request.url.path.startswith("/api/") and not settings.zero_trust_enforce_mtls
            and not public_auth):
        principal = getattr(request.state, "principal", None)
        path = request.url.path
        privileged_operation = (
            (path == "/api/v1/ai/providers/probe" and request.method == "POST")
            or (path.startswith("/api/v1/auth/users") and request.method not in {"GET", "HEAD", "OPTIONS"})
            or (path == "/api/v1/workspaces" and request.method == "POST")
            or (path == "/api/v1/ai/models" and request.method == "POST")
            or (path == "/api/v1/technology/profiles" and request.method == "POST")
            or (path.startswith("/api/v1/platform/research/claims/")
                and path.endswith("/assess") and request.method == "POST")
            or (path.startswith("/api/v1/future/technologies/")
                and path.endswith("/transition") and request.method == "POST")
            or (path.startswith("/api/v1/platform/evolution/candidates/")
                and path.endswith("/transition") and request.method == "POST")
            or (path.startswith("/api/v1/ai/models/") and request.method == "PATCH")
            or (path.startswith("/api/v1/ai/models/") and path.endswith("/lifecycle")
                and request.method == "POST")
        )
        if privileged_operation:
            if (not principal or principal.get("auth_type") not in {"session", "scim"}
                    or (principal.get("auth_type") == "session"
                        and (principal.get("role") != "admin" or not principal.get("mfa_verified")))):
                return _security_headers(JSONResponse(
                    status_code=403,
                    content={"detail": "A distinct MFA-verified administrator approval is required",
                             "reason": "privileged_operation_requires_approval"}))
            approval_id = request.headers.get("x-nexora-approval-id", "")
            approval_granted = False
            if approval_id:
                raw_body = await request.body()
                async def replay_body_without_mtls():
                    nonlocal raw_body
                    if raw_body is not None:
                        current = raw_body
                        raw_body = None
                        return {"type": "http.request", "body": current, "more_body": False}
                    return {"type": "http.disconnect"}
                request._receive = replay_body_without_mtls
                try:
                    approval_payload = json.loads(raw_body or b"{}")
                    if isinstance(approval_payload, dict):
                        from nexora.api.approvals import approval_store
                        approval_granted = approval_store.consume(
                            approval_id,
                            executor_id=("scim-service" if principal.get("auth_type") == "scim"
                                         else str(principal["user_id"])),
                            tenant_id=str(principal.get("workspace_id", "default")),
                            method=request.method, path=path, payload=approval_payload)
                except (ValueError, TypeError, UnicodeDecodeError):
                    approval_granted = False
            if not approval_granted:
                return _security_headers(JSONResponse(
                    status_code=403,
                    content={"detail": "A valid, matching, unused approval is required",
                             "reason": "privileged_operation_requires_approval"}))

    workspace_id = "default"
    if request.url.path.startswith("/api/"):
        principal = getattr(request.state, "principal", None)
        if principal:
            workspace_id = principal.get("workspace_id", "default")
    workspace_token = set_current_workspace(workspace_id)
    try:
        response = await call_next(request)
    finally:
        reset_current_workspace(workspace_token)
        if 'scim_ephemeral_session_id' in locals() and scim_ephemeral_session_id:
            zero_trust_engine.revoke_session(scim_ephemeral_session_id)
    if request.url.path.startswith("/api/") and request.url.path != "/api/v1/metrics":
        route = request.scope.get("route")
        route_label = getattr(route, "path", "__unmatched__")
        request_metrics.observe(request.method, route_label, response.status_code,
                                time.perf_counter() - started)
    return _security_headers(response)


app.include_router(router)
app.include_router(future_router)
app.include_router(platform_router)
app.include_router(interoperability_router)
app.include_router(approvals_router)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": __version__, "status": "running"}


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/ready", tags=["system"])
def readiness() -> JSONResponse:
    """Report readiness only when the persistent database passes integrity checks."""
    result = store.health_check()
    if queue_store is not None:
        result["queue"] = queue_store.health_check()
        if result["queue"]["status"] != "ready":
            result["status"] = "unavailable"
    status_code = 200 if result["status"] == "ready" else 503
    return JSONResponse(status_code=status_code, content=result)


@app.get("/api/v1/capabilities", tags=["research"])
def capabilities() -> dict[str, object]:
    items = list_capabilities()
    return {"count": len(items), "items": items}


@app.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    page = Path(__file__).parent / "dashboard" / "index.html"
    return FileResponse(page, media_type="text/html")


@app.get("/dashboard.js", include_in_schema=False)
def dashboard_script() -> FileResponse:
    script = Path(__file__).parent / "dashboard" / "dashboard.js"
    return FileResponse(script, media_type="text/javascript")

from nexora.observability_otel import configure_otel, shutdown_otel

_otel_providers = configure_otel(app)


@app.on_event("shutdown")
def _shutdown_telemetry() -> None:
    shutdown_otel(_otel_providers)
