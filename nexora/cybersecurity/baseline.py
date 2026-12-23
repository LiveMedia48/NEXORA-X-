"""Defensive configuration baseline checks; performs no network scanning."""
from __future__ import annotations
from typing import Any

def assess_baseline(settings: dict[str, Any]) -> dict[str, Any]:
    checks = [
        ("debug_disabled", settings.get("debug") is False,
         "Disable debug mode outside local development."),
        ("https_enabled", settings.get("https") is True,
         "Serve public deployments over HTTPS."),
        ("secret_not_default", settings.get("secret_is_default") is False,
         "Replace default or placeholder secrets with randomly generated values."),
        ("least_privilege", settings.get("least_privilege") is True,
         "Grant integrations only the permissions they require."),
        ("backups_enabled", settings.get("backups") is True,
         "Enable and periodically test encrypted backups."),
    ]
    results = [{"id": key, "passed": passed, "recommendation": advice}
               for key, passed, advice in checks]
    score = round(100 * sum(x["passed"] for x in results) / len(results))
    return {"score": score, "checks": results,
            "scope": "User-supplied configuration only; not a penetration test."}
