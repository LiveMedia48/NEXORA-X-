# Knowledge graph and vector memory

The authenticated platform API now supports an append-only, user-scoped
knowledge graph and vector retrieval on the existing SQLite research-note
store.

## Knowledge graph

- `POST /api/v1/platform/knowledge-graph/entities`
- `GET /api/v1/platform/knowledge-graph/entities`
- `POST /api/v1/platform/knowledge-graph/relations`
- `GET /api/v1/platform/knowledge-graph/entities/{entity_id}/subgraph`

Relations are accepted only when both endpoints exist in the current user's
graph. Confidence is bounded to [0, 1]. The current subgraph operation is one
hop; this is not a graph database or recursive query planner.

## Vector memory

- `POST /api/v1/platform/vector-memory/documents`
- `POST /api/v1/platform/vector-memory/search`

Vectors are supplied by the caller, so any embedding model can be connected
without coupling the platform to a single provider. The current implementation
uses exact cosine similarity over SQLite-backed records and scans at most 5,000
documents per request. It is suitable for small indexes and integration
prototyping, not large-scale approximate-nearest-neighbor search. No embedding
model is bundled or falsely represented as configured.

Both capabilities reuse append-only research-note storage and filter every
read/write by the authenticated user ID. This preserves the current storage
schema and requires no database migration.
