"""Deterministic plugin registration and dependency ordering."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable
from nexora.core.contracts import CORE_API_VERSION, Plugin, PluginDependencyError

@dataclass(frozen=True, slots=True)
class PluginSpec:
    plugin_id: str
    version: str
    factory: Callable[[], Plugin]
    api_version: str = CORE_API_VERSION
    dependencies: tuple[str, ...] = ()
    optional_dependencies: tuple[str, ...] = ()
    capabilities: frozenset[str] = field(default_factory=frozenset)

class PluginRegistry:
    def __init__(self, *, supported_api_versions: frozenset[str] = frozenset({CORE_API_VERSION})):
        self._supported_api_versions = supported_api_versions
        self._specs: dict[str, PluginSpec] = {}

    def register(self, spec: PluginSpec) -> None:
        if not spec.plugin_id or len(spec.plugin_id) > 128:
            raise ValueError("plugin_id must contain 1 to 128 characters")
        if spec.plugin_id in self._specs:
            raise ValueError(f"plugin already registered: {spec.plugin_id}")
        if spec.api_version not in self._supported_api_versions:
            raise ValueError(f"unsupported plugin API version: {spec.api_version}")
        if spec.plugin_id in spec.dependencies or spec.plugin_id in spec.optional_dependencies:
            raise PluginDependencyError("a plugin cannot depend on itself")
        if set(spec.dependencies) & set(spec.optional_dependencies):
            raise PluginDependencyError("dependencies cannot also be optional")
        self._specs[spec.plugin_id] = spec

    def get(self, plugin_id: str) -> PluginSpec:
        return self._specs[plugin_id]

    def specs(self) -> tuple[PluginSpec, ...]:
        return tuple(self._specs.values())

    def ordered_specs(self) -> tuple[PluginSpec, ...]:
        for spec in self._specs.values():
            missing = set(spec.dependencies) - self._specs.keys()
            if missing:
                raise PluginDependencyError(f"{spec.plugin_id} missing dependencies: {', '.join(sorted(missing))}")
        ordered, temporary, permanent = [], set(), set()
        def visit(plugin_id: str) -> None:
            if plugin_id in permanent: return
            if plugin_id in temporary:
                raise PluginDependencyError(f"plugin dependency cycle detected at {plugin_id}")
            temporary.add(plugin_id)
            for dependency in sorted(self._specs[plugin_id].dependencies): visit(dependency)
            temporary.remove(plugin_id)
            permanent.add(plugin_id)
            ordered.append(self._specs[plugin_id])
        for plugin_id in sorted(self._specs): visit(plugin_id)
        return tuple(ordered)
