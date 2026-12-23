"""Provider integration registry; credentials are never stored here."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Integration:
    provider_id: str
    display_name: str
    category: str
    enabled: bool
    requires_credentials: bool
    credential_env_vars: tuple[str, ...]
    documentation_url: str | None = None


class IntegrationRegistry:
    def __init__(self) -> None:
        self._items: dict[str, Integration] = {}

    def register(self, item: Integration) -> None:
        if item.provider_id in self._items:
            raise ValueError(f"Integration already registered: {item.provider_id}")
        self._items[item.provider_id] = item

    def list(self) -> list[dict[str, object]]:
        return [
            {"provider_id": x.provider_id, "display_name": x.display_name,
             "category": x.category, "enabled": x.enabled,
             "requires_credentials": x.requires_credentials,
             "credential_env_vars": list(x.credential_env_vars),
             "documentation_url": x.documentation_url}
            for x in self._items.values()
        ]


integration_registry = IntegrationRegistry()
integration_registry.register(Integration(
    provider_id="openai", display_name="OpenAI API", category="ai",
    enabled=False, requires_credentials=True,
    credential_env_vars=("OPENAI_API_KEY",),
    documentation_url="https://platform.openai.com/docs/",
))
integration_registry.register(Integration(
    provider_id="anthropic", display_name="Anthropic API", category="ai",
    enabled=False, requires_credentials=True,
    credential_env_vars=("ANTHROPIC_API_KEY",),
    documentation_url="https://docs.anthropic.com/",
))

integration_registry.register(Integration(
    provider_id="ollama", display_name="Ollama Local Models", category="ai",
    enabled=False, requires_credentials=False,
    credential_env_vars=("OLLAMA_BASE_URL", "OLLAMA_MODEL"),
    documentation_url="https://ollama.com/",
))
