"""Runtime lifecycle, health supervision, vendor contracts and safety interlocks.

This module is transport-agnostic. It never discovers hardware or starts background
threads: callers explicitly request probes and operations. Non-idempotent operations
are never retried automatically.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from .drivers import DeviceConfig, DeviceDriver, HardwareError, _DRIVER_IMPL


class RuntimeState:
    DISABLED = "disabled"
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DEGRADED = "degraded"
    BACKOFF = "backoff"
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded retry policy for read-only health probes only."""
    max_attempts: int = 3
    initial_delay_seconds: float = 0.25
    maximum_delay_seconds: float = 2.0
    multiplier: float = 2.0

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        if not 0 <= self.initial_delay_seconds <= 5:
            raise ValueError("initial_delay_seconds must be between 0 and 5")
        if not self.initial_delay_seconds <= self.maximum_delay_seconds <= 10:
            raise ValueError("maximum_delay_seconds must be >= initial delay and <= 10")
        if not 1 <= self.multiplier <= 4:
            raise ValueError("multiplier must be between 1 and 4")


@dataclass
class HealthSnapshot:
    device_id: str
    state: str
    checked_at: float | None = None
    last_success_at: float | None = None
    consecutive_failures: int = 0
    next_probe_at: float = 0.0
    last_error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "state": self.state,
            "checked_at": self.checked_at,
            "last_success_at": self.last_success_at,
            "consecutive_failures": self.consecutive_failures,
            "next_probe_at": self.next_probe_at,
            "last_error": self.last_error,
            "result": dict(self.result),
        }


class DeviceRuntime:
    """Thread-safe lifecycle wrapper around an existing stateless device driver.

    A successful health probe opens the logical session. The underlying driver may
    still open/close a socket per operation. Callers must explicitly probe first.
    """

    def __init__(
        self,
        device: DeviceConfig,
        driver: DeviceDriver | None = None,
        *,
        retry_policy: RetryPolicy | None = None,
        health_ttl_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if not 1 <= health_ttl_seconds <= 3600:
            raise ValueError("health_ttl_seconds must be between 1 and 3600")
        self.device = device
        self.driver = driver or _DRIVER_IMPL[device.driver]
        self.retry_policy = retry_policy or RetryPolicy()
        self.health_ttl_seconds = health_ttl_seconds
        self._clock = clock
        self._sleep = sleeper
        self._lock = threading.RLock()
        self._snapshot = HealthSnapshot(
            device_id=device.device_id,
            state=RuntimeState.DISCONNECTED if device.enabled else RuntimeState.DISABLED,
        )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot.as_dict()

    def probe(self, *, force: bool = False) -> dict[str, Any]:
        """Perform a bounded read-only health probe; never issue device commands."""
        with self._lock:
            if not self.device.enabled:
                self._snapshot.state = RuntimeState.DISABLED
                raise PermissionError("Hardware device is disabled")
            now = self._clock()
            if self._snapshot.state == RuntimeState.CLOSED:
                raise HardwareError("Hardware runtime is closed")
            if (not force and self._snapshot.state == RuntimeState.CONNECTED
                    and self._snapshot.checked_at is not None
                    and now - self._snapshot.checked_at < self.health_ttl_seconds):
                return self._snapshot.as_dict()
            if not force and now < self._snapshot.next_probe_at:
                self._snapshot.state = RuntimeState.BACKOFF
                raise HardwareError("Hardware health probe is in backoff")

            self._snapshot.state = RuntimeState.CONNECTING
            delay = self.retry_policy.initial_delay_seconds
            last_error: Exception | None = None
            for attempt in range(self.retry_policy.max_attempts):
                try:
                    result = self.driver.health(self.device)
                    if not isinstance(result, dict) or result.get("reachable") is not True:
                        raise HardwareError("Hardware health probe did not confirm reachability")
                    checked = self._clock()
                    self._snapshot.state = RuntimeState.CONNECTED
                    self._snapshot.checked_at = checked
                    self._snapshot.last_success_at = checked
                    self._snapshot.consecutive_failures = 0
                    self._snapshot.next_probe_at = 0.0
                    self._snapshot.last_error = None
                    self._snapshot.result = dict(result)
                    return self._snapshot.as_dict()
                except Exception as exc:
                    last_error = exc
                    if attempt + 1 < self.retry_policy.max_attempts and delay:
                        self._sleep(delay)
                        delay = min(delay * self.retry_policy.multiplier,
                                    self.retry_policy.maximum_delay_seconds)

            self._snapshot.consecutive_failures += 1
            self._snapshot.checked_at = self._clock()
            self._snapshot.state = RuntimeState.DEGRADED
            self._snapshot.last_error = type(last_error).__name__ if last_error else "HardwareError"
            backoff = min(
                self.retry_policy.initial_delay_seconds
                * (self.retry_policy.multiplier ** min(self._snapshot.consecutive_failures - 1, 8)),
                self.retry_policy.maximum_delay_seconds,
            )
            self._snapshot.next_probe_at = self._clock() + backoff
            raise HardwareError("Hardware health probe failed") from last_error

    def execute(
        self, operation: str, payload: dict[str, Any], *,
        approved: bool = False, interlocks: "InterlockPolicy | None" = None,
        interlock_state: Mapping[str, bool] | None = None,
    ) -> dict[str, Any]:
        """Execute once after a fresh health probe; never retries a command."""
        with self._lock:
            if self._snapshot.state == RuntimeState.CLOSED:
                raise HardwareError("Hardware runtime is closed")
            if self._snapshot.state != RuntimeState.CONNECTED:
                raise HardwareError("Hardware device must pass an explicit health probe before operation")
            checked = self._snapshot.checked_at
            if checked is None or self._clock() - checked >= self.health_ttl_seconds:
                self._snapshot.state = RuntimeState.DEGRADED
                raise HardwareError("Hardware health snapshot is stale; probe again")
            if interlocks is not None:
                interlocks.assert_safe(interlock_state or {})
            try:
                result = self.driver.execute(self.device, operation, payload, approved)
                if not isinstance(result, dict):
                    raise HardwareError("Hardware driver returned a non-object result")
                return result
            except Exception:
                self._snapshot.state = RuntimeState.DEGRADED
                self._snapshot.consecutive_failures += 1
                self._snapshot.last_error = "operation_failed"
                self._snapshot.next_probe_at = self._clock() + self.retry_policy.initial_delay_seconds
                raise

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self._snapshot.state != RuntimeState.CLOSED:
                self._snapshot.state = (
                    RuntimeState.DISABLED if not self.device.enabled else RuntimeState.DISCONNECTED
                )
                self._snapshot.checked_at = None
                self._snapshot.result = {}
            return self._snapshot.as_dict()

    def close(self) -> dict[str, Any]:
        with self._lock:
            self._snapshot.state = RuntimeState.CLOSED
            self._snapshot.checked_at = None
            self._snapshot.result = {}
            return self._snapshot.as_dict()


@dataclass(frozen=True)
class InterlockPolicy:
    """Fail-closed set of independently observed safety conditions."""
    required_conditions: tuple[str, ...]

    def __post_init__(self) -> None:
        if (not self.required_conditions
                or len(self.required_conditions) > 32
                or len(set(self.required_conditions)) != len(self.required_conditions)
                or any(not isinstance(item, str)
                       or not item.replace("_", "").isalnum()
                       or len(item) > 64 for item in self.required_conditions)):
            raise ValueError("Interlock conditions must be 1 to 32 unique safe identifiers")

    def assert_safe(self, observed: Mapping[str, bool]) -> None:
        if not isinstance(observed, Mapping):
            raise PermissionError("Safety interlock state is unavailable")
        failed = [
            name for name in self.required_conditions
            if name not in observed or observed[name] is not True
        ]
        if failed:
            raise PermissionError("Safety interlock is not satisfied: " + ", ".join(failed))


class VendorAdapter(Protocol):
    """Manufacturer adapter contract. Implementations must document hardware scope."""
    API_VERSION: int
    VENDOR: str
    MODEL_FAMILY: str

    def health(self, device: DeviceConfig) -> dict[str, Any]: ...
    def capabilities(self, device: DeviceConfig) -> dict[str, Any]: ...
    def execute(
        self, device: DeviceConfig, operation: str,
        payload: dict[str, Any], approved: bool,
    ) -> dict[str, Any]: ...


class VendorAdapterRegistry:
    """Explicit registry for reviewed vendor adapters; no implicit package loading."""
    API_VERSION = 1

    def __init__(self) -> None:
        self._adapters: dict[str, VendorAdapter] = {}
        self._lock = threading.RLock()

    def register(self, adapter_id: str, adapter: VendorAdapter) -> None:
        if (not isinstance(adapter_id, str)
                or not adapter_id.replace("_", "").replace("-", "").isalnum()
                or not 1 <= len(adapter_id) <= 64):
            raise ValueError("Vendor adapter id is invalid")
        required = ("health", "capabilities", "execute")
        if any(not callable(getattr(adapter, method, None)) for method in required):
            raise TypeError("Vendor adapter must implement health, capabilities and execute")
        if getattr(adapter, "API_VERSION", None) != self.API_VERSION:
            raise ValueError("Vendor adapter API version is incompatible")
        for field_name in ("VENDOR", "MODEL_FAMILY"):
            value = getattr(adapter, field_name, None)
            if not isinstance(value, str) or not value.strip() or len(value) > 120:
                raise ValueError(f"Vendor adapter must declare {field_name}")
        with self._lock:
            if adapter_id in self._adapters:
                raise ValueError("Vendor adapter is already registered")
            self._adapters[adapter_id] = adapter

    def get(self, adapter_id: str) -> VendorAdapter:
        with self._lock:
            try:
                return self._adapters[adapter_id]
            except KeyError as exc:
                raise KeyError("Vendor adapter is not registered") from exc

    def inventory(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"adapter_id": key, "vendor": value.VENDOR,
                 "model_family": value.MODEL_FAMILY,
                 "api_version": value.API_VERSION}
                for key, value in sorted(self._adapters.items())
            ]


vendor_adapters = VendorAdapterRegistry()


class HardwareFleetRuntime:
    """Explicit inventory and health-monitor coordinator for configured devices.

    Construction is metadata-only. No transport is opened until probe_all() or
    probe(device_id) is called by an operator or a scheduled monitoring task.
    """

    def __init__(
        self,
        devices: list[DeviceConfig],
        *,
        runtime_factory: Callable[[DeviceConfig], DeviceRuntime] | None = None,
    ) -> None:
        if len(devices) > 128:
            raise ValueError("Hardware fleet is limited to 128 configured devices")
        ids = [device.device_id for device in devices]
        if len(ids) != len(set(ids)):
            raise ValueError("Hardware fleet device IDs must be unique")
        factory = runtime_factory or (lambda device: DeviceRuntime(device))
        self._runtimes = {
            device.device_id: factory(device) for device in devices
        }
        self._lock = threading.RLock()

    def inventory(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"device_id": device_id,
                 "domain": runtime.device.domain,
                 "driver": runtime.device.driver,
                 "enabled": runtime.device.enabled,
                 "health": runtime.snapshot()}
                for device_id, runtime in sorted(self._runtimes.items())
            ]

    def probe(self, device_id: str, *, force: bool = False) -> dict[str, Any]:
        with self._lock:
            runtime = self._runtimes.get(device_id)
            if runtime is None:
                raise KeyError("Hardware device is not in this fleet")
        return runtime.probe(force=force)

    def probe_all(self, *, force: bool = False) -> list[dict[str, Any]]:
        """Probe each enabled device independently; one failure does not stop the fleet."""
        results = []
        with self._lock:
            items = list(sorted(self._runtimes.items()))
        for device_id, runtime in items:
            try:
                health = runtime.probe(force=force)
                results.append({"device_id": device_id, "ok": True, "health": health})
            except Exception as exc:
                results.append({
                    "device_id": device_id,
                    "ok": False,
                    "state": runtime.snapshot()["state"],
                    "error": type(exc).__name__,
                })
        return results

    def execute(
        self, device_id: str, operation: str, payload: dict[str, Any], *,
        approved: bool = False, interlocks: "InterlockPolicy | None" = None,
        interlock_state: Mapping[str, bool] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            runtime = self._runtimes.get(device_id)
            if runtime is None:
                raise KeyError("Hardware device is not in this fleet")
        return runtime.execute(
            operation, payload, approved=approved,
            interlocks=interlocks, interlock_state=interlock_state,
        )

    def remove(self, device_id: str) -> dict[str, Any]:
        with self._lock:
            runtime = self._runtimes.pop(device_id, None)
        if runtime is None:
            raise KeyError("Hardware device is not in this fleet")
        return runtime.close()

    def close(self) -> None:
        with self._lock:
            runtimes = list(self._runtimes.values())
        for runtime in runtimes:
            runtime.close()
