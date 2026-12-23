"""Low-overhead, process-local Prometheus metrics for HTTP API traffic."""
from __future__ import annotations

from threading import Lock
from typing import Any


_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


class RequestMetrics:
    """Thread-safe request counters and bounded-memory latency histograms.

    Route labels must be FastAPI route templates or fixed middleware labels,
    never raw request paths containing user-controlled identifiers.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._counts: dict[tuple[str, str, int], int] = {}
        self._histograms: dict[tuple[str, str], dict[str, Any]] = {}

    def observe(self, method: str, route: str, status: int, duration_seconds: float) -> None:
        method = method.upper()
        route = route if route.startswith("/api/") or route.startswith("__") else "__unmatched__"
        duration = max(0.0, float(duration_seconds))
        with self._lock:
            count_key = (method, route, int(status))
            self._counts[count_key] = self._counts.get(count_key, 0) + 1
            key = (method, route)
            histogram = self._histograms.setdefault(
                key, {"count": 0, "sum": 0.0, "buckets": [0] * len(_BUCKETS)}
            )
            histogram["count"] += 1
            histogram["sum"] += duration
            for index, bound in enumerate(_BUCKETS):
                if duration <= bound:
                    histogram["buckets"][index] += 1

    def render(self) -> str:
        with self._lock:
            counts = dict(self._counts)
            histograms = {
                key: {"count": value["count"], "sum": value["sum"],
                      "buckets": tuple(value["buckets"])}
                for key, value in self._histograms.items()
            }
        lines = [
            "# HELP nexora_http_requests_total Total HTTP API requests.",
            "# TYPE nexora_http_requests_total counter",
        ]
        for (method, route, status), count in sorted(counts.items()):
            lines.append(
                f'nexora_http_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}'
            )
        lines.extend([
            "# HELP nexora_http_request_duration_seconds HTTP API request latency.",
            "# TYPE nexora_http_request_duration_seconds histogram",
        ])
        for (method, route), values in sorted(histograms.items()):
            for bound, count in zip(_BUCKETS, values["buckets"]):
                lines.append(
                    f'nexora_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="{bound:g}"}} {count}'
                )
            lines.append(
                f'nexora_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="+Inf"}} {values["count"]}'
            )
            lines.append(
                f'nexora_http_request_duration_seconds_sum{{method="{method}",route="{route}"}} {values["sum"]:.9f}'
            )
            lines.append(
                f'nexora_http_request_duration_seconds_count{{method="{method}",route="{route}"}} {values["count"]}'
            )
        return "\n".join(lines) + "\n"


request_metrics = RequestMetrics()
