"""Opt-in bounded microbenchmarks; results are local measurements, not rankings."""
from __future__ import annotations
import hashlib
import time
from typing import Any
from nexora.performance.resource_manager import resource_manager
def run_local_benchmark(duration_seconds: float = 0.25) -> dict[str, Any]:
    if isinstance(duration_seconds,bool) or not isinstance(duration_seconds,(int,float)): raise ValueError("duration_seconds must be a number")
    if not 0.05<=float(duration_seconds)<=1.0: raise ValueError("duration_seconds must be between 0.05 and 1.0 seconds")
    payload=b"NEXORA-X bounded CPU benchmark payload"*64
    deadline=time.perf_counter()+float(duration_seconds); started=time.perf_counter()
    iterations=0; digest=b""
    while iterations==0 or time.perf_counter()<deadline:
        digest=hashlib.sha256(payload+digest).digest(); iterations+=1
    elapsed=max(time.perf_counter()-started,1e-9); snapshot=resource_manager.snapshot()
    return {"benchmark":"sha256_cpu_throughput_v1","iterations":iterations,"elapsed_seconds":round(elapsed,6),
        "operations_per_second":round(iterations/elapsed,2),"digest_prefix":digest.hex()[:16],
        "resource_profile":snapshot.profile,"cpu_count":snapshot.cpu_count,"measurement_scope":"local_process_only",
        "comparison_warning":"Not a cross-device score; repeat under controlled load for comparisons."}
