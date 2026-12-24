"""Bounded, read-only HTTP load test for an operator-owned NEXORA-X deployment."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
import statistics
import sys
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil((percentile / 100) * len(ordered)) - 1)
    return ordered[index]


def validate_target(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("target must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("target must not contain credentials or a URL fragment")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("target port is invalid")
    return url


def run_load_test(
    target: str,
    requests: int = 100,
    concurrency: int = 10,
    timeout: float = 5.0,
    token: str | None = None,
) -> dict[str, object]:
    """Issue bounded GET requests only; never mutates application state."""
    target = validate_target(target)
    if not 1 <= requests <= 100_000:
        raise ValueError("requests must be between 1 and 100000")
    if not 1 <= concurrency <= 128:
        raise ValueError("concurrency must be between 1 and 128")
    if not 0.1 <= timeout <= 60:
        raise ValueError("timeout must be between 0.1 and 60 seconds")
    if token is not None and (not token.strip() or len(token) > 4096 or "\r" in token or "\n" in token):
        raise ValueError("token must be non-empty and at most 4096 characters")

    def one_request(_: int) -> tuple[int, float, str | None]:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(target, headers=headers, method="GET")
        started = perf_counter()
        try:
            with urlopen(request, timeout=timeout) as response:
                status = int(response.status)
                response.read(1)
                return status, perf_counter() - started, None
        except HTTPError as exc:
            return int(exc.code), perf_counter() - started, None
        except (URLError, TimeoutError, OSError) as exc:
            return 0, perf_counter() - started, type(exc).__name__

    wall_started = perf_counter()
    durations: list[float] = []
    statuses: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="nexora-load") as pool:
        futures = [pool.submit(one_request, index) for index in range(requests)]
        for future in as_completed(futures):
            status, elapsed, error = future.result()
            durations.append(elapsed)
            if error:
                errors[error] += 1
            else:
                statuses[str(status)] += 1

    successful = sum(count for status, count in statuses.items() if status.startswith("2"))
    failed = requests - successful
    elapsed_seconds = perf_counter() - wall_started
    return {
        "target": target,
        "method": "GET",
        "requests": requests,
        "concurrency": concurrency,
        "successful_2xx": successful,
        "failed": failed,
        "status_counts": dict(sorted(statuses.items())),
        "transport_errors": dict(sorted(errors.items())),
        "latency_ms": {
            "min": round(min(durations, default=0) * 1000, 2),
            "mean": round(statistics.fmean(durations) * 1000, 2) if durations else 0.0,
            "p50": round(_percentile(durations, 50) * 1000, 2),
            "p95": round(_percentile(durations, 95) * 1000, 2),
            "max": round(max(durations, default=0) * 1000, 2),
        },
        "elapsed_seconds": round(elapsed_seconds, 3),
        "requests_per_second": round(requests / elapsed_seconds, 2) if elapsed_seconds > 0 else 0.0,
        "note": "Read-only GET requests; results are a smoke/load signal, not a capacity certification.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a bounded read-only HTTP load test")
    parser.add_argument("--url", default="http://127.0.0.1:8000/health")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--token-env", default="API_ACCESS_TOKEN",
                        help="Environment variable containing an optional bearer token")
    args = parser.parse_args()
    try:
        token = os.environ.get(args.token_env) or None
        result = run_load_test(args.url, args.requests, args.concurrency, args.timeout, token)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    if result["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
