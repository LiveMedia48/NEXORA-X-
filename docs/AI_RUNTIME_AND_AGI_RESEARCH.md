# AI Runtime and AGI Research Boundaries

## Production AI runtime

The new nexora.ai.runtime module adds a provider-neutral adapter contract and explicit registry. Existing OpenAI, Anthropic, Gemini, Ollama and OpenAI-compatible provider classes can be wrapped with LegacyProviderAdapter. Routing is an ordered bounded fallback chain. The current legacy provider contract is prompt-only; provider-native chat, streaming and tool schemas remain separate future adapters.

The runtime also provides bounded context selection, an owner-scoped in-process lexical memory reference backend, validated plans, tool allow-lists, approval gates, call/argument/output limits, bounded parallel worker coordination, output validation, deterministic quality checks and drift signals.

The included MemoryStore is not durable across restarts. Production long-term memory must use the existing encrypted persistence and tenant-isolation layers.

## AGI research boundary

The cognitive architecture module is a deterministic symbolic perception-memory-attention simulation. It is not an AGI, learned foundation model, autonomous real-world system, or evidence of general intelligence. It has no external tools, network access, persistent memory, or physical-world control.

## Verification

Run pytest -q tests/test_ai_runtime.py tests/test_cognitive_simulation.py and then the full test suite. Live provider tests require operator credentials and network access; these unit tests use deterministic fakes.
