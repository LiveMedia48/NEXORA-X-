# Qdrant vector backend

SQLite exact cosine search remains the default. To use an operator-managed
Qdrant service, set:

- `NEXORA_VECTOR_BACKEND=qdrant`
- `NEXORA_QDRANT_URL=https://your-qdrant-service`
- `NEXORA_QDRANT_API_KEY` when the service requires authentication.
- `NEXORA_QDRANT_COLLECTION_PREFIX` (safe lowercase prefix, default `nexora`).

Plain HTTP is accepted only for loopback development. Redirects are disabled,
responses are bounded, and every point carries an authenticated owner ID and
named index; all searches include both filters. Collections are separated by
index, vector dimensions and (for text embeddings) embedding provider/model.
The service creates collections on first write; the image/service and backup
policy must be operated by the deployment owner.

The Qdrant server is an external dependency and is not installed or started by
NEXORA-X. If it is unavailable, the API fails rather than silently falling
back to SQLite. SQLite remains available by setting `NEXORA_VECTOR_BACKEND=sqlite`.
