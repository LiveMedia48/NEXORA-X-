# Provider-neutral embeddings

Text-to-vector adapters are available for OpenAI, Ollama, Google Gemini and
OpenAI-compatible embeddings endpoints.

Authenticated endpoints:

- `POST /api/v1/platform/vector-memory/ingest-text`
- `POST /api/v1/platform/vector-memory/search-text`

The ingest endpoint embeds the supplied text and stores the vector in the
current user's SQLite vector index. Text search embeds the query and performs
exact cosine similarity over that index. The selected embedding provider and
model are returned as metadata; API credentials remain server-side.

Provider configuration:

- OpenAI: `OPENAI_API_KEY`; default model `text-embedding-3-small`.
- Ollama: configured loopback `OLLAMA_BASE_URL`; defaults to
  `nomic-embed-text`, which must be installed locally or overridden with a
  model that supports the Ollama `/api/embed` endpoint.
- Gemini: `GOOGLE_AI_API_KEY`; default model `gemini-embedding-001`.
- OpenAI-compatible: `NEXORA_OPENAI_COMPAT_BASE_URL`,
  optional `NEXORA_OPENAI_COMPAT_API_KEY`, and
  `NEXORA_OPENAI_COMPAT_EMBEDDING_MODEL`.

Embedding calls transmit text to the selected provider and may incur charges.
Each user can maintain multiple named indexes; all vectors within one index
must share dimensions. Use a different `index_name` when changing embedding
models or dimensions. The default retrieval backend is exact SQLite cosine search. An optional
Qdrant backend is available for a separately managed vector service; see
[Qdrant backend configuration](QDRANT_VECTOR_BACKEND.md).


Text search validates that the requested provider/model matches the provider/model
recorded for every document in the selected named index. Unlabelled manually
supplied vectors cannot be mixed with provider-embedded text documents in a
text-search index; use a separate `index_name` for each embedding space.
