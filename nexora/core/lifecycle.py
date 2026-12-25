"""Failure-isolated plugin startup, health checks and graceful shutdown."""
from __future__ import annotations
import asyncio
import inspect
import logging
from dataclasses import dataclass
from typing import Any, Mapping
from nexora.core.contracts import Plugin, PluginContext, PluginHealth, PluginLifecycleError, PluginState
from nexora.core.registry import PluginRegistry

logger = logging.getLogger(__name__)

@dataclass(slots=True)
class PluginRuntime:
    plugin: Plugin
    state: PluginState = PluginState.REGISTERED
    error: str | None = None

class LifecycleManager:
    def __init__(self, *, config: Mapping[str, Any] | None = None, services: Mapping[str, Any] | None = None, shutdown_timeout: float = 10.0):
        if shutdown_timeout <= 0: raise ValueError("shutdown_timeout must be positive")
        self._config, self._services = dict(config or {}), dict(services or {})
        self._shutdown_timeout = shutdown_timeout
        self._runtimes: dict[str, PluginRuntime] = {}
        self._started: list[str] = []
        self._lock = asyncio.Lock()
        self._closed = False

    @property
    def states(self) -> dict[str, PluginState]:
        return {key: item.state for key, item in self._runtimes.items()}

    async def _invoke(self, value):
        return await value if inspect.isawaitable(value) else value

    async def start(self, registry: PluginRegistry) -> dict[str, PluginState]:
        async with self._lock:
            if self._closed: raise PluginLifecycleError("lifecycle manager is already shut down")
            ordered = registry.ordered_specs()
            for spec in ordered:
                if spec.plugin_id in self._runtimes: raise PluginLifecycleError(f"plugin already managed: {spec.plugin_id}")
                self._runtimes[spec.plugin_id] = PluginRuntime(spec.factory())
            for spec in ordered:
                runtime = self._runtimes[spec.plugin_id]
                failed = [name for name in spec.dependencies if self._runtimes[name].state != PluginState.RUNNING]
                if failed:
                    runtime.state, runtime.error = PluginState.DEGRADED, "dependencies unavailable: " + ", ".join(failed)
                    continue
                runtime.state = PluginState.STARTING
                try:
                    context = PluginContext(spec.plugin_id, spec.api_version, self._config, self._services)
                    await self._invoke(runtime.plugin.initialize(context))
                    runtime.state = PluginState.RUNNING
                    self._started.append(spec.plugin_id)
                except Exception as exc:
                    runtime.state, runtime.error = PluginState.FAILED, f"{type(exc).__name__}: {exc}"
                    logger.exception("NEXORA plugin startup failed: %s", spec.plugin_id)
            return self.states

    async def health(self) -> dict[str, PluginHealth]:
        results = {}
        for plugin_id, runtime in self._runtimes.items():
            if runtime.state != PluginState.RUNNING:
                results[plugin_id] = PluginHealth(runtime.state.value, runtime.error or "")
                continue
            try:
                results[plugin_id] = await asyncio.wait_for(self._invoke(runtime.plugin.health()), self._shutdown_timeout)
            except Exception as exc:
                runtime.state, runtime.error = PluginState.DEGRADED, f"{type(exc).__name__}: {exc}"
                results[plugin_id] = PluginHealth("degraded", runtime.error)
        return results

    async def shutdown(self) -> dict[str, PluginState]:
        async with self._lock:
            if self._closed: return self.states
            self._closed = True
            for plugin_id in reversed(self._started):
                runtime = self._runtimes[plugin_id]
                runtime.state = PluginState.STOPPING
                try:
                    await asyncio.wait_for(self._invoke(runtime.plugin.shutdown()), self._shutdown_timeout)
                    runtime.state = PluginState.STOPPED
                except Exception as exc:
                    runtime.state, runtime.error = PluginState.FAILED, f"{type(exc).__name__}: {exc}"
                    logger.exception("NEXORA plugin shutdown failed: %s", plugin_id)
            return self.states
