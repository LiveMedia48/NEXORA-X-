"""Opt-in bounded host benchmarks; measurements are local, not rankings."""
from __future__ import annotations

import hashlib
import os
import tempfile
import time
from typing import Any

from nexora.performance.resource_manager import resource_manager


def run_local_benchmark(duration_seconds: float = 0.25) -> dict[str, Any]:
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)):
        raise ValueError("duration_seconds must be a number")
    if not 0.05 <= float(duration_seconds) <= 1.0:
        raise ValueError("duration_seconds must be between 0.05 and 1.0 seconds")

    # CPU: fixed-size SHA-256 operations over a bounded in-memory payload.
    payload = b"NEXORA-X bounded CPU benchmark payload" * 64
    deadline = time.perf_counter() + float(duration_seconds)
    started = time.perf_counter()
    iterations = 0
    digest = b""
    while iterations == 0 or time.perf_counter() < deadline:
        digest = hashlib.sha256(payload + digest).digest()
        iterations += 1
    cpu_elapsed = max(time.perf_counter() - started, 1e-9)

    # Memory: repeatedly copy a fixed 1 MiB buffer for a short bounded interval.
    memory_payload = bytes(1024 * 1024)
    memory_deadline = time.perf_counter() + min(0.05, float(duration_seconds) / 2)
    memory_bytes = 0
    memory_started = time.perf_counter()
    while memory_bytes == 0 or time.perf_counter() < memory_deadline:
        copied = memoryview(memory_payload).tobytes()
        memory_bytes += len(copied)
    memory_elapsed = max(time.perf_counter() - memory_started, 1e-9)

    # Storage: one 1 MiB temporary-file write with fsync; always removed on close.
    storage = {"state": "Unknown", "reason": "Not measured"}
    storage_payload = bytes(1024 * 1024)
    storage_started = time.perf_counter()
    try:
        with tempfile.TemporaryFile() as handle:
            handle.write(storage_payload)
            handle.flush()
            os.fsync(handle.fileno())
        storage_elapsed = max(time.perf_counter() - storage_started, 1e-9)
        storage = {
            "state": "Measured",
            "bytes_written": len(storage_payload),
            "elapsed_seconds": round(storage_elapsed, 6),
            "throughput_mib_per_second": round((len(storage_payload) / (1024 ** 2)) / storage_elapsed, 2),
            "scope": "temporary_file_fsync",
        }
    except OSError as exc:
        storage = {"state": "Partial", "reason": f"Temporary storage benchmark unavailable: {type(exc).__name__}"}

    snapshot = resource_manager.snapshot()
    return {
        "benchmark": "nexora_host_microbench_v1",
        "cpu": {
            "algorithm": "sha256",
            "iterations": iterations,
            "elapsed_seconds": round(cpu_elapsed, 6),
            "operations_per_second": round(iterations / cpu_elapsed, 2),
            "digest_prefix": digest.hex()[:16],
        },
        "memory": {
            "block_bytes": len(memory_payload),
            "bytes_copied": memory_bytes,
            "elapsed_seconds": round(memory_elapsed, 6),
            "throughput_mib_per_second": round((memory_bytes / (1024 ** 2)) / memory_elapsed, 2),
        },
        "storage": storage,
        "resource_profile": snapshot.profile,
        "cpu_count": snapshot.cpu_count,
        "measurement_scope": "local_process_and_temporary_filesystem",
        "comparison_warning": "Not a cross-device score; filesystem cache, background load and power policy affect results.",
    }
