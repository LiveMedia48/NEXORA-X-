"""Stable contracts; this module must not import domain implementations."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, runtime_checkable

CORE_API_VERSION = "1"

class PluginState(str, Enum):
    REGISTERED = "registered"
    STARTING = "starting"
    RUNNING = "running"
    DEGRADED = "degraded"
    FAILED = "failed"
    STOPPING = "stopping"
    STOPPED = "stopped"

@dataclass(frozen=True, slots=True)
class PluginContext:
    instance_id: str
    api_version: str = CORE_API_VERSION
    config: Mapping[str, Any] = field(default_factory=dict)
    services: Mapping[str, Any] = field(default_factory=dict)

@dataclass(frozen=True, slots=True)
class PluginHealth:
    status: str
    message: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)

@runtime_checkable
class Plugin(Protocol):
    async def initialize(self, context: PluginContext) -> None: ...
    async def shutdown(self) -> None: ...
    async def health(self) -> PluginHealth: ...

class CoreContractError(RuntimeError): pass
class PluginDependencyError(CoreContractError): pass
class PluginLifecycleError(CoreContractError): pass
class ProviderUnavailable(CoreContractError): pass

@dataclass(frozen=True, slots=True)
class AIRequest:
    prompt: str
    model: str | None = None
    system_instruction: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

@dataclass(frozen=True, slots=True)
class AIResponse:
    text: str
    provider: str
    model: str
    request_id: str | None = None
    usage: Mapping[str, int] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)

@runtime_checkable
class AIProvider(Protocol):
    @property
    def provider_id(self) -> str: ...
    async def generate(self, request: AIRequest) -> AIResponse: ...
