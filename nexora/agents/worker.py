"""Standalone polling worker for the SQLite or distributed PostgreSQL task queue."""
from __future__ import annotations

import argparse
import os
import platform
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable

from nexora.config import settings
from nexora.security.vault import load_vault_secrets

# Resolve centralized credentials before runtime and queue modules capture settings.
load_vault_secrets(settings)

from nexora.agents.runtime import agent_runtime, queue_store
from nexora.performance.resource_manager import resource_manager
from nexora.security.identity import identity_store
from nexora.storage.tenancy import set_current_workspace, reset_current_workspace


def _report_cluster_resources() -> None:
    """Publish a throttled, short-lived heartbeat when using the shared PostgreSQL queue."""
    if queue_store is None:
        return
    now = time.monotonic()
    with _heartbeat_lock:
        global _last_cluster_report
        if now - _last_cluster_report < 15:
            return
        _last_cluster_report = now
    snapshot = resource_manager.snapshot()
    node_id = f"{platform.node()[:80] or 'unknown-host'}:{os.getpid()}"
    try:
        queue_store.report_node_resources(
            node_id, snapshot.to_dict(), resource_manager.worker_limit(maximum=32)
        )
    except Exception as exc:
        # Telemetry must never stop task processing; a later poll retries the heartbeat.
        with _heartbeat_lock:
            _last_cluster_report = 0.0
        print(f"cluster_resource_heartbeat_unavailable={type(exc).__name__}", flush=True)


_heartbeat_lock = threading.Lock()
_last_cluster_report = 0.0


def run_worker(
    poll_interval: float = 1.0,
    lease_seconds: int = 300,
    once: bool = False,
    stop_event: threading.Event | None = None,
    on_task: Callable[[str, str], None] | None = None,
) -> int:
    if not 0.1 <= poll_interval <= 60:
        raise ValueError("poll_interval must be between 0.1 and 60 seconds")
    if not 1 <= lease_seconds <= 3600:
        raise ValueError("lease_seconds must be between 1 and 3600 seconds")
    stop = stop_event or threading.Event()
    processed = 0
    while not stop.is_set():
        _report_cluster_resources()
        task = None
        for workspace_id in identity_store.list_workspace_ids():
            workspace_token = set_current_workspace(workspace_id)
            try:
                task = agent_runtime.run_next(lease_seconds=lease_seconds)
            finally:
                reset_current_workspace(workspace_token)
            if task is not None:
                break
        if task is not None:
            processed += 1
            if on_task is not None:
                on_task(task.task_id, task.status)
        elif once:
            break
        else:
            stop.wait(poll_interval)
        if once:
            break
    return processed


def run_workers(
    concurrency: int | None = None,
    poll_interval: float = 1.0,
    lease_seconds: int = 300,
    once: bool = False,
    stop_event: threading.Event | None = None,
    on_task: Callable[[str, str], None] | None = None,
) -> int:
    """Run queue consumers using an adaptive default unless explicitly configured."""
    if concurrency is None:
        concurrency = resource_manager.worker_limit(maximum=32)
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= 32:
        raise ValueError("concurrency must be an integer between 1 and 32")
    if concurrency == 1:
        return run_worker(poll_interval, lease_seconds, once, stop_event, on_task)
    stop = stop_event or threading.Event()
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="nexora-worker") as pool:
        futures = [
            pool.submit(run_worker, poll_interval, lease_seconds, once, stop, on_task)
            for _ in range(concurrency)
        ]
        return sum(future.result() for future in futures)


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXORA-X durable agent queue worker")
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--lease-seconds", type=int, default=300)
    parser.add_argument("--once", action="store_true", help="Process at most one task per worker and exit")
    parser.add_argument("--concurrency", type=int, default=None,
                        help="Parallel queue consumers (1-32); default adapts to host resources")
    args = parser.parse_args()
    stop = threading.Event()

    def request_stop(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_stop)

    def report(task_id: str, status: str) -> None:
        print(f"task_id={task_id} status={status}", flush=True)

    processed = run_workers(
        concurrency=args.concurrency,
        poll_interval=args.poll_interval,
        lease_seconds=args.lease_seconds,
        once=args.once,
        stop_event=stop,
        on_task=report,
    )
    print(f"worker_stopped processed={processed}", flush=True)


if __name__ == "__main__":
    main()
