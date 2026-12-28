"""Regression tests for NEXORA-X core architecture primitives."""
import asyncio
import pytest
from nexora.core.api_versioning import ApiVersion, is_compatible
from nexora.core.contracts import PluginContext, PluginDependencyError, PluginHealth, PluginState
from nexora.core.events import Event, EventBus
from nexora.core.lifecycle import LifecycleManager
from nexora.core.registry import PluginRegistry, PluginSpec
from nexora.core.resources import ResourceBudget, ResourceLimitExceeded

class FakePlugin:
    def __init__(self, fail_start=False): self.fail_start, self.started, self.stopped = fail_start, False, False
    async def initialize(self, context: PluginContext):
        if self.fail_start: raise RuntimeError("intentional startup failure")
        self.started = True
    async def shutdown(self): self.stopped = True
    async def health(self): return PluginHealth("healthy")

def test_registry_orders_dependencies_and_rejects_cycles_and_missing_dependencies():
    registry = PluginRegistry()
    registry.register(PluginSpec("consumer", "1.0.0", FakePlugin, dependencies=("base",)))
    registry.register(PluginSpec("base", "1.0.0", FakePlugin))
    assert [x.plugin_id for x in registry.ordered_specs()] == ["base", "consumer"]
    cycle = PluginRegistry()
    cycle.register(PluginSpec("alpha", "1.0.0", FakePlugin, dependencies=("beta",)))
    cycle.register(PluginSpec("beta", "1.0.0", FakePlugin, dependencies=("alpha",)))
    with pytest.raises(PluginDependencyError, match="cycle"): cycle.ordered_specs()
    missing = PluginRegistry()
    missing.register(PluginSpec("consumer", "1.0.0", FakePlugin, dependencies=("missing",)))
    with pytest.raises(PluginDependencyError, match="missing dependencies"): missing.ordered_specs()

def test_registry_rejects_duplicate_and_unsupported_api_contract():
    registry = PluginRegistry()
    spec = PluginSpec("sample", "1.0.0", FakePlugin)
    registry.register(spec)
    with pytest.raises(ValueError, match="already registered"): registry.register(spec)
    with pytest.raises(ValueError, match="unsupported"): registry.register(PluginSpec("future", "1.0.0", FakePlugin, api_version="2"))

def test_lifecycle_isolates_failures_and_supports_shutdown():
    async def run():
        registry = PluginRegistry()
        registry.register(PluginSpec("good", "1.0.0", FakePlugin))
        registry.register(PluginSpec("bad", "1.0.0", lambda: FakePlugin(True)))
        registry.register(PluginSpec("dependent", "1.0.0", FakePlugin, dependencies=("bad",)))
        manager = LifecycleManager(shutdown_timeout=1)
        state = await manager.start(registry)
        assert state == {"bad": PluginState.FAILED, "dependent": PluginState.DEGRADED, "good": PluginState.RUNNING}
        assert (await manager.health())["good"].status == "healthy"
        stopped = await manager.shutdown()
        assert stopped["good"] == PluginState.STOPPED
        assert await manager.shutdown() == stopped
    asyncio.run(run())

def test_event_bus_bounds_queues_and_reports_dropped_events():
    async def run():
        bus = EventBus(queue_size=1)
        queue = await bus.subscribe("edge.telemetry")
        event = Event("edge.telemetry", {"value": 42})
        assert (await bus.publish(event)).delivered == 1
        result = await bus.publish(event)
        assert result.delivered == 0 and result.dropped == 1
        assert queue.get_nowait() == event
        await bus.unsubscribe("edge.telemetry", queue)
        assert (await bus.publish(event)).delivered == 0
    asyncio.run(run())

def test_resource_budget_bounds_concurrency_and_releases_slots():
    async def run():
        budget = ResourceBudget(max_concurrency=1, acquire_timeout=0.01)
        gate = asyncio.Event()
        task = asyncio.create_task(budget.run(lambda: gate.wait(), timeout=1))
        await asyncio.sleep(0)
        with pytest.raises(ResourceLimitExceeded, match="capacity"):
            await budget.run(lambda: asyncio.sleep(0), timeout=1)
        gate.set()
        assert await task is True
        assert budget.metrics["active"] == 0 and budget.metrics["completed"] == 1
    asyncio.run(run())

def test_resource_budget_enforces_operation_deadline():
    async def run():
        budget = ResourceBudget()
        with pytest.raises(ResourceLimitExceeded, match="deadline"):
            await budget.run(lambda: asyncio.sleep(1), timeout=0.001)
        assert budget.metrics["active"] == 0
    asyncio.run(run())

def test_api_version_policy():
    assert ApiVersion.parse("1") == ApiVersion(1, 0)
    assert is_compatible("1.0", "1.2")
    assert not is_compatible("1.3", "1.2")
    assert not is_compatible("2.0", "1.9")
    with pytest.raises(ValueError): ApiVersion.parse("v1")
