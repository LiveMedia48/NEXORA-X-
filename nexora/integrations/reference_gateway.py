"""Reference gateway for local protocol and integration testing.

This service deliberately simulates every operation. It never controls physical
equipment, connects to vendor SDKs, or claims that a device is present.
"""
from __future__ import annotations

import hmac
import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from nexora.config import settings
from nexora.integrations.bridges import PROVIDERS


app = FastAPI(
    title="NEXORA-X Reference Gateway",
    version="1.0.0",
    description="Protocol simulator only; no physical hardware is controlled.",
)


def _gateway_token() -> str:
    raw = os.getenv("NEXORA_REFERENCE_GATEWAY_TOKEN")
    if raw is not None:
        return raw.strip()
    configured = settings.reference_gateway_token
    return configured.get_secret_value().strip() if configured else ""


class GatewayRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


@app.get("/health")
def health() -> dict[str, object]:
    if len(_gateway_token()) < 32:
        raise HTTPException(status_code=503, detail="Reference gateway token is not configured")
    return {
        "status": "healthy",
        "mode": "simulation",
        "hardware_connected": False,
    }


@app.post("/v1/{operation}")
def invoke(
    operation: str,
    request: GatewayRequest,
    x_nexora_provider: str = Header(default="", alias="X-NEXORA-Provider"),
    authorization: str = Header(default=""),
) -> dict[str, object]:
    expected = _gateway_token()
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="Reference gateway token is not configured")
    supplied = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Valid gateway bearer token required")

    spec = PROVIDERS.get(x_nexora_provider)
    if spec is None:
        raise HTTPException(status_code=422, detail="Unsupported provider")
    if operation not in spec["operations"]:
        raise HTTPException(status_code=422, detail="Unsupported provider operation")

    return {
        "provider": x_nexora_provider,
        "operation": operation,
        "mode": "simulation",
        "hardware_connected": False,
        "executed": False,
        "message": "Protocol request validated; no physical or vendor operation was executed.",
        "received_payload": request.payload,
    }


def main() -> None:
    import uvicorn

    uvicorn.run(
        "nexora.integrations.reference_gateway:app",
        host=os.getenv("NEXORA_REFERENCE_GATEWAY_HOST", settings.reference_gateway_host),
        port=int(os.getenv("NEXORA_REFERENCE_GATEWAY_PORT", str(settings.reference_gateway_port))),
        log_level="info",
    )


if __name__ == "__main__":
    main()
