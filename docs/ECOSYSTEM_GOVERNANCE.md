# NEXORA-X ecosystem governance foundation

This increment adds workspace memory, evidence-gated evolution governance and declarative extension trust contracts.

## Workspace-scoped memory

- POST /api/v1/platform/memory explicitly stores a record for the authenticated user in the current workspace.
- GET /api/v1/platform/memory lists that user's records.
- GET /api/v1/platform/memory/recall?q=... performs bounded lexical ranking and returns provenance.
- Records are append-only and use the existing tenant-aware SQLite research-note store. This is lexical retrieval, not vector or embedding-based semantic search. Secret-like metadata keys are rejected; do not store credentials or highly sensitive information.

## Governed technology evolution

- POST /api/v1/platform/evolution/candidates creates a technology or upgrade proposal.
- GET /api/v1/platform/evolution/candidates lists latest states; GET /{id} returns one candidate.
- POST /{id}/transition enforces discovered → analyzed → validated → simulated → approved → integrated, with rejection/deprecation exits.
- Validation and simulation require evidence references. Approval and integration require an administrator who is not the proposer. Every state change is an append-only event.
- Governance does not install packages, modify production code, deploy models or operate hardware.

## Declarative extension trust

nexora.extensions.manifest validates extension identity, semantic version, API version, safe relative entrypoint, artifact SHA-256 and a narrow capability allow-list. Ed25519 signatures can be checked against a separately pinned public key. It never imports or executes extension code. The validator explicitly reports sandboxed=false: a real OS/container sandbox and signed artifact distribution pipeline remain prerequisites for executing third-party code.

## Long-horizon compatibility

New technologies enter as discovered candidates, accumulate independent evidence, pass simulation and security review, then require explicit approval before integration. Maturity labels are evidence classifications, not predictions of commercial availability. A 2051 technology forecast is not guaranteed.
