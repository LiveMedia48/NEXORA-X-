"""Safe vendor research planning; external sources must be fetched and verified separately."""
from __future__ import annotations
from typing import Any


def build_vendor_research_plan(profile: dict[str, Any]) -> dict[str, Any]:
    identifiers = profile.get("identifiers", {})
    manufacturer = profile.get("manufacturer")
    model = profile.get("model")
    identity = " ".join(str(item) for item in (manufacturer, model) if item) or "unknown device"
    vid = identifiers.get("vid")
    pid = identifiers.get("pid")
    queries = [
        f"{identity} official product page",
        f"{identity} official user manual filetype:pdf",
        f"{identity} official developer API SDK documentation",
        f"{identity} driver download official support",
        f"{identity} firmware release notes compatibility",
        f"{identity} protocol specification licensing",
    ]
    if vid is not None and pid is not None:
        queries.insert(0, f"USB VID {vid} PID {pid} manufacturer product database")
    return {
        "status": "research_required",
        "identity_basis": "known profile" if manufacturer or model else "unknown device identifiers",
        "queries": queries,
        "preferred_sources": ["manufacturer domain", "official standards body",
                              "vendor-maintained source repository"],
        "verification_requirements": ["confirm exact model and hardware revision",
            "record source URL and retrieval date", "check SDK/driver license",
            "verify firmware compatibility and supported operating systems"],
        "credentials_required": False,
        "note": "This is a research plan, not evidence that documentation or an SDK was found.",
    }
