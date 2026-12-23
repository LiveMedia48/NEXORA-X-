"""NEXORA-X FastAPI entry point."""

from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse

from nexora import __version__
from nexora.api.routes import router
from nexora.config import settings
from nexora.technology_catalog import list_capabilities

app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "Modular technology research foundation. Roadmap entries do not imply "
        "that external hardware or provider services are already connected."
    ),
)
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
