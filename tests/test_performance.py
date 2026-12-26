from __future__ import annotations

import pytest

from nexora.performance.resource_manager import (
    BoundedWorkQueue, PROFILES, ResourceCapacityExceeded, ResourceManager,
)


def test_resource_manager_returns_valid_profile_and_budgets(monkeypatch):
    manager = ResourceManager()
    monkeypatch.setattr(manager, "_memory", lambda: (8 * 1024**3, 4 * 1024**3, 50.0, False))
    snapshot = manager.snapshot()
    assert snapshot.profile == "balanced"
    assert snapshot.cpu_count >= 1
    assert manager.budgets(snapshot.profile)["max_workers"] == 2


@pytest.mark.parametrize(("total_gib", "available_ratio", "expected"), [
    (4, 0.5, "low_resource"), (8, 0.5, "balanced"),
    (16, 0.5, "high_performance"), (16, 0.05, "emergency"),
])
def test_adaptive_profile_thresholds(total_gib, available_ratio, expected):
    manager = ResourceManager()
    profile, _ = manager._select_profile(
        int(total_gib * 1024**3), int(total_gib * 1024**3 * available_ratio)
    )
    assert profile == expected


def test_profile_override_is_validated_and_applied():
    manager = ResourceManager("battery_saving")
    assert manager.profile().name == "battery_saving"
    with pytest.raises(ValueError):
        ResourceManager("unknown")


def test_all_declared_profiles_have_conservative_bounded_limits():
    assert set(PROFILES) == {"low_resource", "balanced", "high_performance",
        "maximum_throughput", "server", "battery_saving", "emergency"}
    for profile in PROFILES.values():
        assert 1 <= profile.max_workers <= 64
        assert 1 <= profile.max_queue_size <= 10000
        assert 1 <= profile.max_concurrent_ai <= profile.max_workers


def test_bounded_queue_rejects_overflow_without_blocking():
    work = BoundedWorkQueue[str](maxsize=2)
    assert work.submit("one") and work.submit("two")
    assert not work.submit("three")
    assert work.qsize() == 2
    assert work.get() == "one"
    work.task_done()
    assert work.submit("three")


@pytest.mark.parametrize("invalid", [0, -1, True, 1.5])
def test_bounded_queue_rejects_invalid_capacity(invalid):
    with pytest.raises(ValueError):
        BoundedWorkQueue(invalid)


def test_snapshot_does_not_require_psutil(monkeypatch):
    manager = ResourceManager()
    monkeypatch.setattr(manager, "_memory", lambda: (None, None, None, False))
    snapshot = manager.snapshot()
    assert snapshot.profile == "low_resource"
    assert snapshot.cpu_percent is None
    assert snapshot.memory_total_bytes is None



@pytest.mark.parametrize(("total_gib", "cpu_count", "expected"), [
    (4, 8, 1),
    (8, 8, 2),
    (16, 8, 4),
    (64, 2, 2),
])
def test_worker_limit_enforces_profile_and_cpu_capacity(monkeypatch, total_gib, cpu_count, expected):
    manager = ResourceManager()
    monkeypatch.setattr(
        manager, "_memory",
        lambda: (total_gib * 1024**3, total_gib * 1024**3 // 2, 50.0, False),
    )
    from importlib import import_module
    resource_module = import_module("nexora.performance.resource_manager")
    monkeypatch.setattr(resource_module.os, "cpu_count", lambda: cpu_count)
    assert manager.worker_limit() == expected


def test_worker_limit_respects_explicit_upper_bound(monkeypatch):
    manager = ResourceManager()
    monkeypatch.setattr(manager, "_memory", lambda: (32 * 1024**3, 16 * 1024**3, 50.0, False))
    from importlib import import_module
    resource_module = import_module("nexora.performance.resource_manager")
    monkeypatch.setattr(resource_module.os, "cpu_count", lambda: 16)
    assert manager.worker_limit(maximum=3) == 3
    with pytest.raises(ValueError):
        manager.worker_limit(maximum=0)



def test_ai_admission_gate_enforces_profile_capacity_and_releases_slot():
    manager = ResourceManager("battery_saving")
    with manager.ai_slot(timeout=0):
        with pytest.raises(ResourceCapacityExceeded):
            with manager.ai_slot(timeout=0):
                pass
    with manager.ai_slot(timeout=0):
        pass


def test_ai_admission_gate_validates_capacity_and_timeout():
    from nexora.performance.resource_manager import AdaptiveAdmissionGate

    gate = AdaptiveAdmissionGate()
    with pytest.raises(ValueError):
        with gate.slot(0):
            pass
    with pytest.raises(ValueError):
        with gate.slot(1, timeout=-1):
            pass



def test_local_benchmark_is_bounded_and_reports_local_measurement():
    from nexora.performance.benchmark import run_local_benchmark
    result = run_local_benchmark(0.05)
    assert result["benchmark"] == "nexora_host_microbench_v1"
    assert result["cpu"]["iterations"] > 0 and result["cpu"]["operations_per_second"] > 0
    assert result["memory"]["bytes_copied"] > 0
    assert result["memory"]["throughput_mib_per_second"] > 0
    assert result["storage"]["state"] in {"Measured", "Partial"}
    assert result["measurement_scope"] == "local_process_and_temporary_filesystem"
    with pytest.raises(ValueError):
        run_local_benchmark(2.0)


def test_accelerator_registry_reports_verified_adapter_without_guessing():
    from nexora.performance.accelerators import (
        accelerator_snapshot, register_accelerator_probe, unregister_accelerator_probe,
    )
    register_accelerator_probe("test_npu", lambda: {
        "device_type": "NPU", "state": "Verified", "vendor": "TestVendor",
        "evidence": ["test adapter"],
    })
    try:
        snapshot = accelerator_snapshot()
        npu = next(item for item in snapshot["items"] if item.get("device_type") == "NPU")
        assert npu["state"] == "Verified" and npu["vendor"] == "TestVendor"
    finally:
        unregister_accelerator_probe("test_npu")
