"""Low-overhead, capability-aware resource profiles and bounded work queues.

The module is intentionally dependency-light. psutil is used when installed;
otherwise the manager reports only metrics available from the operating system.
It never starts a polling thread or performs hardware discovery during import.
"""
from __future__ import annotations

import os
import queue
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Generic, Iterator, TypeVar


@dataclass(frozen=True)
class ResourceProfile:
    name: str
    max_workers: int
    max_queue_size: int
    max_concurrent_ai: int
    inactive_refresh_seconds: int
    prefetch_enabled: bool
    background_scan_enabled: bool


PROFILES: dict[str, ResourceProfile] = {
    "low_resource": ResourceProfile("low_resource", 1, 32, 1, 60, False, False),
    "balanced": ResourceProfile("balanced", 2, 128, 1, 30, False, False),
    "high_performance": ResourceProfile("high_performance", 4, 512, 2, 15, True, False),
    "maximum_throughput": ResourceProfile("maximum_throughput", 8, 2048, 4, 10, True, True),
    "server": ResourceProfile("server", 8, 4096, 4, 10, True, True),
    "battery_saving": ResourceProfile("battery_saving", 1, 32, 1, 90, False, False),
    "emergency": ResourceProfile("emergency", 1, 8, 1, 120, False, False),
}


@dataclass(frozen=True)
class ResourceSnapshot:
    cpu_count: int
    cpu_percent: float | None
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    memory_percent: float | None
    profile: str
    profile_reason: str
    psutil_available: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class ResourceCapacityExceeded(RuntimeError):
    """Raised when the active resource profile has no available AI execution slot."""


class AdaptiveAdmissionGate:
    """Dynamically enforce a concurrency ceiling without cancelling active work."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._active = 0

    @contextmanager
    def slot(self, capacity: int, timeout: float = 0.05) -> Iterator[None]:
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        if timeout < 0:
            raise ValueError("timeout cannot be negative")
        deadline = time.monotonic() + timeout
        with self._condition:
            while self._active >= capacity:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ResourceCapacityExceeded("AI execution capacity is busy; retry shortly")
                self._condition.wait(remaining)
            self._active += 1
        try:
            yield
        finally:
            with self._condition:
                self._active -= 1
                self._condition.notify_all()


T = TypeVar("T")


class BoundedWorkQueue(Generic[T]):
    """A non-blocking admission queue that rejects work instead of growing forever."""

    def __init__(self, maxsize: int) -> None:
        if isinstance(maxsize, bool) or not isinstance(maxsize, int) or maxsize < 1:
            raise ValueError("maxsize must be a positive integer")
        self._queue: queue.Queue[T] = queue.Queue(maxsize=maxsize)

    def submit(self, item: T) -> bool:
        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            return False

    def get(self, timeout: float | None = None) -> T:
        return self._queue.get(timeout=timeout)

    def task_done(self) -> None:
        self._queue.task_done()

    def qsize(self) -> int:
        return self._queue.qsize()

    @property
    def maxsize(self) -> int:
        return self._queue.maxsize


class ResourceManager:
    """Select conservative defaults from observed host capacity without blocking."""

    def __init__(self, profile_override: str | None = None) -> None:
        if profile_override is not None and profile_override not in PROFILES:
            raise ValueError(f"Unknown resource profile: {profile_override}")
        self._profile_override = profile_override
        self._ai_gate = AdaptiveAdmissionGate()

    @staticmethod
    def _memory() -> tuple[int | None, int | None, float | None, bool]:
        try:
            import psutil

            memory = psutil.virtual_memory()
            return int(memory.total), int(memory.available), round(float(memory.percent), 2), True
        except (ImportError, OSError, AttributeError):
            pass

        if os.name == "nt":
            try:
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                status = MEMORYSTATUSEX()
                status.dwLength = ctypes.sizeof(status)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                    return int(status.ullTotalPhys), int(status.ullAvailPhys), float(status.dwMemoryLoad), False
            except (AttributeError, OSError, TypeError):
                pass
        else:
            try:
                page_size = int(os.sysconf("SC_PAGE_SIZE"))
                total = int(os.sysconf("SC_PHYS_PAGES")) * page_size
                available = int(os.sysconf("SC_AVPHYS_PAGES")) * page_size
                percent = (1.0 - available / total) * 100 if total else None
                return total, available, round(percent, 2) if percent is not None else None, False
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        return None, None, None, False

    @staticmethod
    def _cpu_percent(psutil_available: bool) -> float | None:
        if not psutil_available:
            return None
        try:
            import psutil
            return round(float(psutil.cpu_percent(interval=None)), 2)
        except (ImportError, OSError, AttributeError):
            return None

    def _select_profile(self, total: int | None, available: int | None) -> tuple[str, str]:
        if self._profile_override:
            return self._profile_override, "administrator_override"
        if total is None:
            return "low_resource", "memory_capacity_unavailable_conservative_default"
        gib = total / (1024 ** 3)
        free_ratio = available / total if available is not None and total else 1.0
        if free_ratio < 0.10:
            return "emergency", "available_memory_below_10_percent"
        if gib <= 4.5:
            return "low_resource", "host_memory_at_or_below_4_5_GiB"
        if gib <= 8.5:
            return "balanced", "host_memory_at_or_below_8_5_GiB"
        return "high_performance", "host_memory_above_8_5_GiB"

    def snapshot(self) -> ResourceSnapshot:
        total, available, memory_percent, psutil_available = self._memory()
        profile, reason = self._select_profile(total, available)
        return ResourceSnapshot(
            cpu_count=max(1, os.cpu_count() or 1),
            cpu_percent=self._cpu_percent(psutil_available),
            memory_total_bytes=total,
            memory_available_bytes=available,
            memory_percent=memory_percent,
            profile=profile,
            profile_reason=reason,
            psutil_available=psutil_available,
        )

    def profile(self, name: str | None = None) -> ResourceProfile:
        selected = name or self.snapshot().profile
        try:
            return PROFILES[selected]
        except KeyError as exc:
            raise ValueError(f"Unknown resource profile: {selected}") from exc

    def budgets(self, name: str | None = None) -> dict[str, object]:
        return asdict(self.profile(name))

    def worker_limit(self, maximum: int | None = None) -> int:
        """Return a safe worker count bounded by both host CPUs and profile policy."""
        snapshot = self.snapshot()
        limit = min(snapshot.cpu_count, self.profile(snapshot.profile).max_workers)
        if maximum is not None:
            if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum < 1:
                raise ValueError("maximum must be a positive integer")
            limit = min(limit, maximum)
        return max(1, limit)

    @contextmanager
    def ai_slot(self, timeout: float = 0.05) -> Iterator[None]:
        """Admit AI work under the current profile; active requests finish normally."""
        capacity = self.profile().max_concurrent_ai
        with self._ai_gate.slot(capacity, timeout):
            yield


resource_manager = ResourceManager()
