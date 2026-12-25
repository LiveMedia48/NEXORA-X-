import pytest

from nexora.hardware.drivers import DeviceConfig, HardwareError, PluginDriver
from nexora.hardware.runtime import (
    DeviceRuntime, InterlockPolicy, RetryPolicy, RuntimeState,
    VendorAdapterRegistry,
)


class FakeDriver:
    def __init__(self, outcomes=None):
        self.outcomes = list(outcomes or [{"reachable": True}])
        self.health_calls = 0
        self.execute_calls = 0

    def health(self, device):
        self.health_calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else {"reachable": True}
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def capabilities(self, device):
        return {"operations": ["read", "write"]}

    def execute(self, device, operation, payload, approved):
        self.execute_calls += 1
        return {"operation": operation, "approved": approved}


def make_device(enabled=True):
    return DeviceConfig.parse({
        "id": "runtime-device", "domain": "robotics",
        "driver": "tcp-json", "endpoint": "192.0.2.10", "port": 9000,
        "enabled": enabled,
        "settings": {"command_allowlist": ["status"], "read_only_commands": ["status"]},
    })


def test_runtime_requires_explicit_health_probe_before_execute():
    driver = FakeDriver()
    runtime = DeviceRuntime(make_device(), driver)
    with pytest.raises(HardwareError, match="health probe"):
        runtime.execute("request", {"command": "status"})
    assert driver.execute_calls == 0
    assert runtime.probe()["state"] == RuntimeState.CONNECTED
    assert runtime.execute("request", {"command": "status"})["operation"] == "request"


def test_runtime_probe_retries_only_health_and_recovers():
    driver = FakeDriver([OSError("offline"), {"reachable": True}])
    sleeps = []
    runtime = DeviceRuntime(
        make_device(), driver,
        retry_policy=RetryPolicy(max_attempts=2, initial_delay_seconds=0.1,
                                 maximum_delay_seconds=0.5),
        sleeper=sleeps.append,
    )
    assert runtime.probe()["state"] == RuntimeState.CONNECTED
    assert driver.health_calls == 2
    assert driver.execute_calls == 0
    assert sleeps == [0.1]


def test_runtime_failure_uses_backoff_and_force_probe_recovers():
    clock = [10.0]
    driver = FakeDriver([{"reachable": False}, {"reachable": True}])
    runtime = DeviceRuntime(
        make_device(), driver,
        retry_policy=RetryPolicy(max_attempts=1, initial_delay_seconds=1,
                                 maximum_delay_seconds=2),
        clock=lambda: clock[0], sleeper=lambda _: None,
    )
    with pytest.raises(HardwareError):
        runtime.probe()
    assert runtime.snapshot()["state"] == RuntimeState.DEGRADED
    with pytest.raises(HardwareError, match="backoff"):
        runtime.probe()
    assert runtime.probe(force=True)["state"] == RuntimeState.CONNECTED


def test_runtime_never_retries_non_idempotent_operation():
    driver = FakeDriver()
    def fail(*args):
        driver.execute_calls += 1
        raise OSError("link dropped after write")
    driver.execute = fail
    runtime = DeviceRuntime(make_device(), driver)
    runtime.probe()
    with pytest.raises(OSError):
        runtime.execute("write", {"value": 1}, approved=True)
    assert driver.execute_calls == 1
    assert runtime.snapshot()["state"] == RuntimeState.DEGRADED


def test_runtime_requires_fresh_health_and_close_is_terminal():
    clock = [0.0]
    driver = FakeDriver()
    runtime = DeviceRuntime(make_device(), driver, health_ttl_seconds=2,
                            clock=lambda: clock[0])
    runtime.probe()
    clock[0] = 2.0
    with pytest.raises(HardwareError, match="stale"):
        runtime.execute("request", {})
    runtime.close()
    with pytest.raises(HardwareError, match="closed"):
        runtime.probe(force=True)


def test_disabled_runtime_never_probes():
    driver = FakeDriver()
    runtime = DeviceRuntime(make_device(enabled=False), driver)
    with pytest.raises(PermissionError, match="disabled"):
        runtime.probe()
    assert driver.health_calls == 0


def test_interlock_policy_fails_closed_and_requires_literal_true():
    policy = InterlockPolicy(("emergency_stop_clear", "guard_closed", "deadman_active"))
    with pytest.raises(PermissionError, match="not satisfied"):
        policy.assert_safe({"emergency_stop_clear": True, "guard_closed": True})
    with pytest.raises(PermissionError, match="not satisfied"):
        policy.assert_safe({"emergency_stop_clear": True, "guard_closed": 1,
                            "deadman_active": True})
    policy.assert_safe({"emergency_stop_clear": True, "guard_closed": True,
                        "deadman_active": True})


def test_runtime_checks_interlocks_before_driver_operation():
    driver = FakeDriver()
    runtime = DeviceRuntime(make_device(), driver)
    runtime.probe()
    policy = InterlockPolicy(("estop_clear",))
    with pytest.raises(PermissionError):
        runtime.execute("request", {}, interlocks=policy, interlock_state={})
    assert driver.execute_calls == 0
    runtime.execute("request", {}, interlocks=policy, interlock_state={"estop_clear": True})
    assert driver.execute_calls == 1


def test_vendor_registry_validates_contract_and_inventory():
    class Adapter:
        API_VERSION = 1
        VENDOR = "Example Robotics"
        MODEL_FAMILY = "XR-Series"
        def health(self, device): return {"reachable": True}
        def capabilities(self, device): return {"operations": ["status"]}
        def execute(self, device, operation, payload, approved): return {"ok": True}

    registry = VendorAdapterRegistry()
    registry.register("example_xr", Adapter())
    assert registry.get("example_xr").health(make_device())["reachable"] is True
    assert registry.inventory() == [{
        "adapter_id": "example_xr", "vendor": "Example Robotics",
        "model_family": "XR-Series", "api_version": 1,
    }]
    with pytest.raises(ValueError, match="already registered"):
        registry.register("example_xr", Adapter())


def test_vendor_registry_rejects_incompatible_or_incomplete_adapters():
    class WrongVersion:
        API_VERSION = 2
        VENDOR = "Vendor"
        MODEL_FAMILY = "Model"
        def health(self, device): return {}
        def capabilities(self, device): return {}
        def execute(self, device, operation, payload, approved): return {}

    registry = VendorAdapterRegistry()
    with pytest.raises(ValueError, match="incompatible"):
        registry.register("wrong", WrongVersion())
    with pytest.raises(TypeError, match="must implement"):
        registry.register("missing", object())

def test_entrypoint_plugin_contract_requires_version_and_vendor_metadata():
    class Adapter:
        API_VERSION = 1
        VENDOR = "Acme"
        MODEL_FAMILY = "XR"
        def health(self, device): return {"reachable": True}
        def capabilities(self, device): return {}
        def execute(self, device, operation, payload, approved): return {}

    assert PluginDriver._validate(Adapter()) is not None

    class LegacyAdapter:
        VENDOR = "Acme"
        MODEL_FAMILY = "XR"
        def health(self, device): return {"reachable": True}
        def capabilities(self, device): return {}
        def execute(self, device, operation, payload, approved): return {}

    with pytest.raises(HardwareError, match="API version"):
        PluginDriver._validate(LegacyAdapter())

    class IncompleteAdapter:
        API_VERSION = 1
        VENDOR = "Acme"
        MODEL_FAMILY = "XR"
        def health(self, device): return {"reachable": True}

    with pytest.raises(HardwareError, match="driver contract"):
        PluginDriver._validate(IncompleteAdapter())


def test_fleet_inventory_is_metadata_only_until_explicit_probe():
    driver = FakeDriver()
    runtimes = {}
    def factory(device):
        runtime = DeviceRuntime(device, driver)
        runtimes[device.device_id] = runtime
        return runtime

    from nexora.hardware.runtime import HardwareFleetRuntime
    fleet = HardwareFleetRuntime([make_device()], runtime_factory=factory)
    inventory = fleet.inventory()
    assert inventory[0]["health"]["state"] == RuntimeState.DISCONNECTED
    assert driver.health_calls == 0
    assert fleet.probe_all()[0]["ok"] is True
    assert driver.health_calls == 1
    assert fleet.inventory()[0]["health"]["state"] == RuntimeState.CONNECTED


def test_fleet_health_monitor_isolates_device_failures():
    from nexora.hardware.runtime import HardwareFleetRuntime

    devices = [
        DeviceConfig.parse({
            "id": "device-a", "domain": "robotics", "driver": "tcp-json",
            "endpoint": "192.0.2.10", "port": 9000,
            "settings": {"command_allowlist": ["status"]},
        }),
        DeviceConfig.parse({
            "id": "device-b", "domain": "robotics", "driver": "tcp-json",
            "endpoint": "192.0.2.11", "port": 9000,
            "settings": {"command_allowlist": ["status"]},
        }),
    ]
    drivers = {"device-a": FakeDriver([OSError("offline")]),
               "device-b": FakeDriver([{"reachable": True}])}
    fleet = HardwareFleetRuntime(
        devices, runtime_factory=lambda device: DeviceRuntime(device, drivers[device.device_id],
            retry_policy=RetryPolicy(max_attempts=1, initial_delay_seconds=0,
                                     maximum_delay_seconds=0.5)),
    )
    results = fleet.probe_all()
    assert [row["ok"] for row in results] == [False, True]
    assert fleet.inventory()[0]["health"]["state"] == RuntimeState.DEGRADED
    assert fleet.inventory()[1]["health"]["state"] == RuntimeState.CONNECTED


def test_fleet_rejects_duplicate_ids_and_removal_closes_runtime():
    from nexora.hardware.runtime import HardwareFleetRuntime

    device = make_device()
    with pytest.raises(ValueError, match="unique"):
        HardwareFleetRuntime([device, device])
    fleet = HardwareFleetRuntime([device], runtime_factory=lambda item: DeviceRuntime(item, FakeDriver()))
    removed = fleet.remove("runtime-device")
    assert removed["state"] == RuntimeState.CLOSED
    with pytest.raises(KeyError):
        fleet.probe("runtime-device")


def test_rfcomm_backend_fails_closed_when_platform_socket_family_is_missing(monkeypatch):
    from nexora.hardware.transports import BluetoothRfcommDriver
    monkeypatch.delattr("socket.AF_BLUETOOTH", raising=False)
    with pytest.raises(HardwareError, match="unavailable"):
        BluetoothRfcommDriver()._socket()
