# OpenAI-compatible provider

NEXORA-X can connect to an operator-selected OpenAI-compatible chat-completions
endpoint, including local inference servers and hosted gateways.

Configure these server-side environment variables:

- `NEXORA_OPENAI_COMPAT_BASE_URL`: endpoint origin, optionally ending in `/v1`.
- `NEXORA_OPENAI_COMPAT_MODEL`: model identifier required by the endpoint.
- `NEXORA_OPENAI_COMPAT_API_KEY`: optional bearer credential.

Public endpoints must use HTTPS. Plain HTTP is accepted only for loopback
addresses (`localhost`, `127.0.0.1`, `::1`). URL credentials, query strings,
fragments, and arbitrary URL paths are rejected. The adapter sends one
non-streaming chat-completions request and caps the response body at 8 MiB.
Provider response bodies and credentials are not copied into API errors.

Select `openai-compatible` in `POST /api/v1/ai/generate` or include it in
`AI_PROVIDER_ORDER` for policy-based fallback. Configuration is not proof
that the endpoint is reachable; connectivity must be verified in the target
deployment. Provider usage may transmit prompts and incur charges.


The built-in OpenAI, Anthropic, Gemini and Ollama chat adapters also use a
shared bounded HTTP client: redirects are disabled, response bodies are capped,
timeouts are explicit, and provider response bodies are not echoed in errors.
Prompts are bounded before they are sent.
