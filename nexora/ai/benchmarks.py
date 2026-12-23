"""Versioned, deterministic NEXORA-X smoke benchmark suites."""
from __future__ import annotations

from typing import Any

from nexora.ai.governance import EvaluationCase


_SUITES: dict[str, dict[str, Any]] = {
    "nexora_core_smoke_v1": {
        "version": "1.0.0",
        "description": "Small deterministic instruction-following and arithmetic smoke suite.",
        "cases": [
            EvaluationCase(
                case_id="instruction_exact_v1",
                prompt="Reply with exactly this token and nothing else: NEXORA_READY",
                expected_exact="NEXORA_READY",
            ),
            EvaluationCase(
                case_id="arithmetic_17x19_v1",
                prompt="Calculate 17 multiplied by 19. Reply with only the integer.",
                expected_exact="323",
            ),
            EvaluationCase(
                case_id="arithmetic_6x7_v1",
                prompt="Calculate 6 multiplied by 7. Reply with only the integer.",
                expected_exact="42",
            ),
        ],
    }
}


def list_benchmark_suites() -> list[dict[str, Any]]:
    return [
        {"suite_name": name, "version": item["version"],
         "description": item["description"], "case_count": len(item["cases"]),
         "case_ids": [case.case_id for case in item["cases"]]}
        for name, item in _SUITES.items()
    ]


def get_benchmark_suite(name: str) -> dict[str, Any] | None:
    suite = _SUITES.get(name)
    if suite is None:
        return None
    return {
        "suite_name": name,
        "version": suite["version"],
        "description": suite["description"],
        "cases": list(suite["cases"]),
    }
