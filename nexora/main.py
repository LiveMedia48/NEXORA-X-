"""NEXORA-X FastAPI entry point and security boundary."""
import hmac
import time
from collections import deque
from threading import Lock
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from nexora.observability import request_metrics

from nexora import __version__
from nexora.config import settings
from nexora.technology_catalog import list_capabilities
from nexora.storage.sqlite import store

_REQUEST_BUCKETS: dict[str, deque[float]] = {}
_REQUEST_BUCKETS_LOCK = Lock()


def _rate_limited(client_ip: str, now: float | None = None) -> bool:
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


def _security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Cache-Control"] = "no-store"
    return response


if settings.app_env.lower() == "production" and not settings.api_access_token:
    raise RuntimeError("API_ACCESS_TOKEN must be configured when APP_ENV=production")

from nexora.api.routes import router

app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "Modular technology research foundation. Roadmap entries do not imply "
        "that external hardware or provider services are already connected."
    ),
)


@app.middleware("http")
async def protect_api(request: Request, call_next):
    """Require a configured bearer token for API routes when one is set."""
    if request.url.path.startswith("/api/"):
        started = time.perf_counter()
        client_ip = request.client.host if request.client else "unknown"
        if _rate_limited(client_ip):
            response = JSONResponse(status_code=429, content={"detail": "API rate limit exceeded"},
                                     headers={"Retry-After": "60"})
            request_metrics.observe(request.method, "__rate_limited__", 429,
                                    time.perf_counter() - started)
            return _security_headers(response)
        expected = settings.api_access_token
        if settings.app_env.lower() == "production" and not expected:
            request_metrics.observe(request.method, "__auth_not_configured__", 503,
                                    time.perf_counter() - started)
            return _security_headers(JSONResponse(
                status_code=503, content={"detail": "API authentication is not configured"}))
        if expected:
            supplied = request.headers.get("authorization", "")
            prefix = "Bearer "
            token = supplied[len(prefix):] if supplied.startswith(prefix) else ""
            if not token or not hmac.compare_digest(token, expected):
                request_metrics.observe(request.method, "__unauthorized__", 401,
                                        time.perf_counter() - started)
                return _security_headers(JSONResponse(
                    status_code=401, content={"detail": "Valid bearer token required"},
                    headers={"WWW-Authenticate": "Bearer"}))
    response = await call_next(request)
    if request.url.path.startswith("/api/") and request.url.path != "/api/v1/metrics":
        route = request.scope.get("route")
        route_label = getattr(route, "path", "__unmatched__")
        request_metrics.observe(request.method, route_label, response.status_code,
                                time.perf_counter() - started)
    return _security_headers(response)


app.include_router(router)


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
