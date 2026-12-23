"""Low-overhead, process-local Prometheus metrics for HTTP API traffic."""
from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import DefaultDict


_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


class RequestMetrics:
    """Thread-safe request counters and latency histograms.

    Labels use FastAPI route templates rather than raw URLs to avoid leaking
    identifiers and creating unbounded time-series cardinality.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._counts: DefaultDict[tuple[str, str, int], int] = defaultdict(int)
        self._observations: DefaultDict[tuple[str, str], list[float]] = defaultdict(list)

    def observe(self, method: str, route: str, status: int, duration_seconds: float) -> None:
        key = (method.upper(), route, int(status))
        with self._lock:
            self._counts[key] += 1
            self._observations[(key[0], key[1])].append(max(0.0, float(duration_seconds)))

    def render(self) -> str:
        with self._lock:
            counts = dict(self._counts)
            observations = {key: tuple(values) for key, values in self._observations.items()}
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
        for (method, route), values in sorted(observations.items()):
            for bound in _BUCKETS:
                count = sum(value <= bound for value in values)
                lines.append(
                    f'nexora_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="{bound:g}"}} {count}'
                )
            lines.append(
                f'nexora_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="+Inf"}} {len(values)}'
            )
            lines.append(
                f'nexora_http_request_duration_seconds_sum{{method="{method}",route="{route}"}} {sum(values):.9f}'
            )
            lines.append(
                f'nexora_http_request_duration_seconds_count{{method="{method}",route="{route}"}} {len(values)}'
            )
        return "\n".join(lines) + "\n"


request_metrics = RequestMetrics()
