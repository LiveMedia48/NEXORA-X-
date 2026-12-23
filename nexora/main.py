"""NEXORA-X FastAPI entry point and security boundary."""
import hmac
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from nexora import __version__
from nexora.api.routes import router
from nexora.config import settings
from nexora.technology_catalog import list_capabilities

if settings.app_env.lower() == "production" and not settings.api_access_token:
    raise RuntimeError("API_ACCESS_TOKEN must be configured when APP_ENV=production")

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
        expected = settings.api_access_token
        if settings.app_env.lower() == "production" and not expected:
            return JSONResponse(status_code=503, content={"detail": "API authentication is not configured"})
        if expected:
            supplied = request.headers.get("authorization", "")
            prefix = "Bearer "
            token = supplied[len(prefix):] if supplied.startswith(prefix) else ""
            if not token or not hmac.compare_digest(token, expected):
                return JSONResponse(status_code=401, content={"detail": "Valid bearer token required"},
                                    headers={"WWW-Authenticate": "Bearer"})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


app.include_router(router)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": __version__, "status": "running"}


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/api/v1/capabilities", tags=["research"])
def capabilities() -> dict[str, object]:
    items = list_capabilities()
    return {"count": len(items), "items": items}


@app.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    page = Path(__file__).parent / "dashboard" / "index.html"
    return FileResponse(page, media_type="text/html")
