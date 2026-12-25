# Knowledge graph, vector search and long-term memory

NEXORA-X keeps the original authenticated routes and adds lifecycle operations
without changing the existing request/response contracts.

## Persistence and tenancy

Graph entities, relations, memories and SQLite vector documents are persisted
in the existing `research_notes` table. All graph and memory reads/writes are
scoped by both the feature tag and the authenticated owner tag. The storage
layer now exposes parameterized, tag-filtered reads with keyset pagination,
plus conditional update/delete operations that verify the required owner and
feature tags inside the same write transaction. This avoids loading unrelated
notes and prevents an ID-only delete from crossing tenant boundaries.

Workspace database routing remains provided by `TenantAwareStore`; API-level
knowledge records additionally remain user-scoped. No existing schema version
is changed because the lifecycle operations reuse the current notes table.

## Knowledge graph

Existing routes remain available:

- `POST /api/v1/platform/knowledge-graph/entities`
- `GET /api/v1/platform/knowledge-graph/entities`
- `POST /api/v1/platform/knowledge-graph/relations`
- `GET /api/v1/platform/knowledge-graph/entities/{entity_id}/subgraph`

Additive routes:

- `PATCH /api/v1/platform/knowledge-graph/entities/{entity_id}`
- `DELETE /api/v1/platform/knowledge-graph/entities/{entity_id}`
- `PATCH /api/v1/platform/knowledge-graph/relations/{relation_id}`
- `DELETE /api/v1/platform/knowledge-graph/relations/{relation_id}`

Relation creation still validates that both endpoints belong to the same
owner. Entity deletion removes its incident relations first. Traversal remains
one-hop; recursive graph query planning and graph-native indexes are not
claimed by this implementation.

## Embeddings and vector search

Built-in embedding adapters remain OpenAI, Gemini, Ollama and OpenAI-compatible.
A process-local adapter registry now allows new providers to implement the
small `embed(text, model)` contract without editing the core dispatcher.
Returned vectors are validated for dimension bounds, finite numeric values and
non-zero magnitude. Custom provider names can be used by text-ingest/search
routes after registration by the application.

SQLite vector retrieval remains exact cosine similarity and is bounded to
50,000 matching owner/index documents per operation. SQL tag filtering avoids
scanning unrelated research notes. For larger datasets, configure Qdrant for
approximate nearest-neighbor search; SQLite exact search is not represented as
an ANN index.

Qdrant collection partitioning continues to include index, vector dimension,
provider and model. Every search and delete operation filters by owner and
index; deletes additionally filter by document ID and optional embedding
identity. Qdrant remains an operator-managed external service. When unavailable,
the vector API reports service unavailability rather than silently switching
backends.

## Long-term memory lifecycle

Existing memory create/list/lexical-recall routes remain. Additive routes:

- `PUT /api/v1/platform/memory/{memory_id}`
- `DELETE /api/v1/platform/memory/{memory_id}`
- `POST /api/v1/platform/memory/retention`
- `POST /api/v1/platform/memory/hybrid-recall`

Memory writes deduplicate normalized content per owner. Updates and deletes
verify owner tags at the storage boundary. Retention deletes only records older
than the caller-selected number of days (1–36,500). Semantic vectors associated
with updated/deleted memories are invalidated best-effort; if Qdrant is down,
the durable memory operation still completes and hybrid retrieval filters out
orphaned vector hits by checking active memory IDs.

Hybrid retrieval combines lexical and optional semantic ranks using reciprocal
rank fusion (RRF). Supply a query vector to include vector retrieval; without
one, the endpoint provides lexical ranking with the same fusion response shape.

## Backup, restore, migration and failure behavior

SQLite graph/memory/vector records are included in the existing database backup
and restore because they share the SQLite file. The implementation introduces
no new SQLite migration. Qdrant data is outside SQLite backups and must be
backed up using Qdrant snapshots or the deployment's managed backup service.
Restoring SQLite alone does not restore Qdrant points; operators must coordinate
the two stores or rebuild vector indexes from source records.

Database errors remain surfaced by the storage layer. Qdrant network and HTTP
failures remain explicit; no silent data-loss fallback is performed. Run the
knowledge lifecycle, embedding registry and Qdrant contract tests as part of CI.
