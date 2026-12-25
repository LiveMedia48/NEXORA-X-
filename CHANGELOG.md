## [0.49.0] - 2026-12-24

- Added an explicit host-side JSON-lines capability broker for signed OCI extensions.
- Added per-execution grants that must be declared in the signed manifest; the runner exposes no container network or host filesystem.
- Added brokered workspace memory read/write, research source read, bounded state-space simulation, policy-routed AI inference, and read-only hardware inventory.
- Added a hardware approval request method for active verified workspace operators/admins. It creates a pending two-person approval record only; extensions cannot approve or execute hardware writes.
- Added one hardware approval request per extension run, strict workspace scoping, secret-key rejection and bounded RPC message/call/timeout limits.
- Added an injected SDK and verified staging-copy rehash before extension execution.
- Added regression coverage for broker grants, tenant scoping, operator role enforcement, approval request safety and JSON-lines protocol handshake.

## [0.48.0] - 2026-12-24

- Added Crossref and arXiv publication discovery with bounded HTTPS requests, redirect blocking, DTD/entity rejection and normalized metadata.
- Added explicit import of selected publications into the workspace evidence registry with connector provenance.
- Exposed bounded scholarly search as a read-only AI tool-agent capability.
- Hardened native OpenAI, Anthropic, Gemini and Ollama generation adapters with bounded responses, disabled redirects and sanitized errors.
- Added administrator-only minimal AI provider connectivity probes and dashboard controls.
- Added deterministic regression coverage for publication discovery, AI provider transport, Qdrant adapter contracts and tool-agent integration.
- Corrected the AI provider registry test contract to include the OpenAI-compatible provider.

## [0.47.0] - 2026-12-24

- Added optional Qdrant vector backend for persistent scalable vector storage, retaining SQLite as the default.
- Added owner-filtered Qdrant cosine search and collection separation by named index, vector dimensions and embedding model.
- Added strict Qdrant endpoint transport policy, redirect blocking, bounded responses and API-key header authentication.
- Updated dashboard and vector-memory documentation for selectable backends.
- Automated verification of the newest Qdrant integration remains pending.

## [0.46.0] - 2026-12-24

- Added dashboard interfaces for personal memory, technology evolution governance, future technology roadmap and patent records.
- Fixed personal memory listing to use the same user scope as memory creation and recall.
- Added AI model registry/evaluation dashboard and source evidence inspection controls.
- Updated implementation status; latest dashboard and integration code still awaits automated verification.

## [0.45.0] - 2026-12-24

- Integrated saved digital-twin state vectors as initial conditions for bounded state-space simulation without mutating stored snapshots.
- Added provider-neutral embedding ingestion/search and enforced embedding provider/model consistency within each named vector index.
- Added multi-provider AI tool-agent dashboard controls and bounded Ollama/OpenAI-compatible tool calling.
- Updated release and implementation documentation; newest code-only additions still await automated tests.

## [0.44.0] - 2026-12-24

- Added provider-neutral text embeddings for OpenAI, Ollama, Gemini and OpenAI-compatible endpoints.
- Added text-to-vector ingest and semantic query APIs with named indexes to isolate embedding dimensions.
- Added Ollama and OpenAI-compatible function calling to the bounded AI tool-agent runtime.
- Added dashboard controls for the multi-provider AI tool agent.
- Hardened AI tool-agent HTTP requests by disabling redirects and bounding response sizes.
- Automated tests for the newest embedding and tool-agent integrations remain pending.

## [0.42.0] - 2026-12-24

- Added optional signed-extension execution through a digest-pinned Docker/Podman sandbox with no network, read-only filesystems, dropped capabilities and bounded resources.
- Added dashboard panels for knowledge graph, research evidence, vector retrieval and state-space simulation.
- Added source evidence detail retrieval and completed OpenAI-compatible provider support in model registration/evaluation APIs.
- Updated implementation status and documented security boundaries.
- Automated tests and full integration verification for the newest additions remain pending.

## [0.41.0] - 2026-12-24

- Added configurable OpenAI-compatible chat-completions adapter for local inference servers and hosted gateways, with HTTPS/loopback policy, redirect blocking and bounded responses.
- Added owner-scoped append-only knowledge graph entities/relations and one-hop subgraph API.
- Added SQLite-backed caller-supplied vector memory with exact cosine similarity search; embedding generation remains pluggable.
- Added bounded continuous-time linear state-space simulation using explicit Euler integration; no hardware actuation.
- Added workspace-scoped research source provenance, content fingerprints, linked claims and administrator-reviewed assessments.
- Added documentation describing capability boundaries and external integration requirements.
- Automated tests for these newly added modules are pending and are not represented as passing.

## [0.37.0] - 2026-12-24

- Add workspace-scoped explicit memory storage and lexical recall with provenance.
- Add evidence-gated technology evolution lifecycle with append-only event history and proposer/reviewer separation.
- Add declarative extension manifest validation and Ed25519 signature verification; extension execution remains disabled.

# Changelog

## 0.36.0

- Added generic Wi-Fi/Ethernet TCP JSON and UDP JSON transports with bounded command allow-lists and approval controls.
- Added Bluetooth Classic RFCOMM, USB HID report I/O, UVC video capture for webcams and HDMI-to-USB capture devices, and opt-in read-only audio input metering.
- Added local hardware discovery for network interfaces, serial ports, USB HID and audio devices; BLE scanning and video-index probing require explicit flags.
- Added deterministic fake-transport tests and the universal hardware connectivity guide.
- Added explicit read-only command subsets for generic TCP/RFCOMM protocols; other commands remain approval-gated.
- Clarified that direct HDMI output/CEC/EDID and proprietary device profiles require dedicated OS/vendor adapters.

## 0.35.0

- Added durable two-person hardware write approvals with separate requester/reviewer identities, 15-minute expiry, one-time execution and audit records.
- Rejected inline administrator self-approval; physical writes now require a separate approval and explicit execution step.
- Added dashboard controls for approval requests, review decisions and approved execution.
- Added SQLite schema migration v14 and regression tests for persistence, expiry, separation of duties and replay prevention.
- Added OSC, Art-Net, sACN E1.31 and MIDI protocol transports for live audio/lighting systems.

## 0.34.0

- Added workspace ownership to physical hardware device configuration and enforced workspace-level inventory and operation isolation.
- Tightened physical write controls with Modbus register/coil ranges, SCPI voltage/current ceilings and separate output-enable permission.
- Completed production Docker extras for hardware transports, SAML, SQLCipher and OpenTelemetry; CI smoke-tests all runtime imports and optional serial passthrough.
- Added integration coverage for hardware API access control and all 14 catalog domains.

# Changelog

## 0.33.0

- Added physical hardware transport drivers for Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON, HTTPS JSON and vendor SDK plugins, with operator-configured inventory, capability and health APIs.
- Added per-device write enablement, explicit operation approval, Modbus address ranges, SCPI setpoint limits, OPC UA node allow-lists and MQTT topic-prefix restrictions.
- Added Linux USB serial Docker passthrough overlay, Arduino serial JSON reference firmware, vendor plugin template and dashboard controls.
- Added strict optional SAML 2.0 service-provider login, metadata and ACS endpoints.
- Added optional SQLCipher live database encryption and verified offline migration, plus Vault delivery for encryption and device credentials.
- Added optional OpenTelemetry OTLP traces and metrics export and collector configuration.
- Expanded CI for all 14 hardware domains, SQLCipher integration, SAML/hardware/OTLP runtime imports and serial Compose passthrough.

# Changelog

## 0.32.0

- Added optional SQLCipher live database encryption for central identity and workspace SQLite files.
- Added offline, integrity-checked in-place encryption migration utility and common connection factory for API, worker, backup and restore paths.
- Docker image now includes the SQLCipher runtime and forwards the same optional encryption key to API/worker processes.
- Retained unencrypted SQLite as the default when DATABASE_ENCRYPTION_KEY is not set.

# Changelog

## 0.31.0

- Added operator-configured physical hardware transports: Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON, HTTPS JSON and vendor plugin entry points.
- Added authenticated inventory, capability, health and operation endpoints with approval gates and audit events.
- Added optional strict SAML 2.0 service-provider login, metadata and ACS endpoints with signed response/assertion requirements and request correlation.
- Added tests for hardware driver safety and SAML configuration validation.

# Changelog

## 0.31.0

- Added opt-in physical hardware transports for Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON and HTTPS JSON.
- Added vendor driver extension points, operator-configured device inventory/capabilities/health/operation APIs, role checks, approval gates and audit events.
- Added bounded configuration and transport tests; documented the vendor-specific setup requirements.
- Hardware connections remain opt-in and unvalidated against actual physical models until operator device details are configured.

# Changelog

## 0.30.0

- Added optional HashiCorp Vault KV v2 startup secret loading with production HTTPS enforcement, namespace support, explicit secret-key allow-listing, bounded timeouts and environment/mounted-secret precedence.
- Added tests for Vault path validation, access failures, response validation and precedence.
- Vault remains optional; deployments without VAULT_ADDR retain existing behavior.

## 0.29.0 — 2026-12-24

- Added an optional PostgreSQL distributed task queue using transactional FOR UPDATE SKIP LOCKED claims, workspace-scoped task visibility, expiring leases, stale-worker fencing, bounded retries, cancellation and task history.
- Added a Compose distributed profile with a persistent PostgreSQL queue database and secret-file password injection.
- Added live PostgreSQL concurrency, workspace-isolation, lease-expiry and lifecycle integration tests plus a dedicated CI service job.
- Retained SQLite as the tenant application database; PostgreSQL is explicitly a queue backend, not a claim that the full persistence layer has migrated.


## 0.28.0 — 2026-12-24

- Hardened API, worker and Redis Compose services with bounded CPU, memory and PID resources.
- Dropped all Linux capabilities from API, worker and Redis containers and retained no-new-privileges enforcement.
- Made the worker explicitly run as the unprivileged image account (UID/GID 10001), with an init process and read-only root filesystem.
- Added CI assertions that validate the production worker's effective Compose security and resource configuration.
- Added a bounded, read-only HTTP load-test CLI with request limits, status accounting, transport-error reporting and latency percentiles.


## 0.27.0 — 2026-12-24

- Added Pydantic file-backed secret loading from `/run/secrets` for Docker deployments; existing environment variables retain higher precedence.
- Mounted the host `secrets/` directory read-only in the API container and excluded it from Git.
- Added regression tests for secret-file loading and environment-over-file precedence.
- Documented secure local setup and operational permissions for file-backed credentials.


## 0.26.0 — 2026-12-24

- Passed all 14 gateway URL/token settings into the API container using Compose environment mappings.
- Added a private Docker Compose simulation overlay that connects all 14 technology gateway domains to an authenticated reference gateway.
- Added CI validation for both base and simulation Compose configurations.
- Added a full container-level end-to-end test that invokes every registered gateway domain through the authenticated NEXORA-X API and verifies explicit simulation-only responses, including negative and positive checks for device-affecting approval gates.
- Added an exact-hostname private HTTP allow-list so the isolated Compose gateway can be reached without weakening the default HTTPS requirement for other remote destinations.

## 0.25.0 — 2026-12-24

- Added an authenticated local reference gateway for end-to-end testing of all 14 external technology bridge domains.
- Loaded all documented bridge URLs/tokens and reference gateway settings through the application's `.env`-aware settings, with secrets represented as `SecretStr` and process environment overrides preserved.
- Added explicit provider identity to bridge requests using the `X-NEXORA-Provider` header and aligned the reference gateway request body with the bridge's raw JSON payload contract.
- Reference gateway responses clearly identify simulation mode and confirm that no physical hardware is connected or executed.
- Added tests for gateway authentication, readiness, provider and operation allow-lists, simulation-only semantics and all registered provider health operations.
- Configured branch-scoped workflow concurrency so superseded queued CI runs are cancelled instead of consuming the runner queue.
- Added a Docker Compose simulation overlay that wires all 14 gateway domains to a private authenticated reference gateway, and CI now validates the overlay configuration.
- Added the `nexora-reference-gateway` command and deployment documentation.

## 0.24.0 — 2026-12-23

- Added optional AES-256-GCM authenticated encryption for full-workspace backup archives, using PBKDF2-HMAC-SHA256 key derivation with a random salt and nonce.
- Added authenticated restore with path traversal and symlink rejection; wrong passphrases fail before any destination database is modified.
- PowerShell backup/restore scripts automatically use encrypted archive mode when `BACKUP_ENCRYPTION_PASSPHRASE` is set.
- Added encrypted backup round-trip and wrong-passphrase regression tests.

## 0.23.0 — 2026-12-23

- Added privacy-preserving AI runtime telemetry for provider success/failure/skips and latency; prompts, outputs and credentials are never persisted.
- Added workspace-scoped runtime metrics API with request counts, success rate, mean/p95 latency and error-type aggregation.
- Added per-model health endpoint comparing latest evaluation results with prior runs of the same suite and flagging pass-rate drops or quality-gate failures.
- Added schema v13 runtime event storage and regression tests for privacy and drift signals.

## 0.22.0 — 2026-12-23

- Added AI model lifecycle stages: development, candidate, production and retired.
- Candidate/production promotion requires an enabled model with a latest evaluation run containing zero failures and meeting the configurable minimum pass rate (default 90%).
- Added transactional production replacement per provider, audited stage history, explicit transition reasons and automatic production-to-candidate demotion when a model is disabled.
- Added administrator-only lifecycle transition and history APIs, schema v12 migration and regression tests.

## 0.21.0 — 2026-12-23

- Added CodeQL security-extended analysis, Bandit high-severity/high-confidence checks, strict pip-audit dependency scanning and pull-request dependency review.
- Updated cryptography to the patched 50.x line and pytest to 9.0.3+ after dependency audit identified advisories in the prior constraints.

## 0.20.0 — 2026-12-23

- Added opt-in SCIM group-to-role mapping configured as an explicit JSON allow-list of stable SCIM group externalIds to viewer/operator/admin roles.
- Role changes are recomputed transactionally on group create, rename, membership changes and deletion; multiple mapped groups use the highest configured role.
- Admin elevation occurs only when explicitly configured; the last active workspace administrator cannot be demoted, and failed demotions roll back the group change.
- Added startup validation and regression tests for role mapping configuration, role precedence and last-admin protection.

## 0.19.0 — 2026-12-23

- Added SCIM 2.0 Groups resources with workspace-scoped create/list/get/PUT/PATCH/delete operations.
- Added bounded membership add/remove/replace operations; group members must be provisioned SCIM users in the same workspace.
- Added schema v11 group and membership tables with composite tenant-scoped foreign keys and cascading cleanup.
- Added regression tests for group lifecycle, membership updates and cross-workspace member rejection.

## 0.18.0 — 2026-12-23

- Added workspace-scoped SCIM 2.0 Users provisioning with discovery endpoints, create, list, filtered pagination, get, PUT/PATCH and deactivation operations.
- Added dedicated constant-time checked SCIM bearer credentials and workspace scoping independent of normal user sessions.
- Provisioned accounts receive the least-privilege viewer role; existing accounts are linked only within the selected workspace and only when email is verified.
- SCIM deactivation revokes active sessions and protects the last active workspace administrator.
- Added schema v10 SCIM identity mappings and lifecycle/API tests.

## 0.17.0 — 2026-12-23

- Added optional Redis-backed atomic sliding-window API rate limiting shared across application replicas.
- Configured Docker Compose to run a private bounded-memory Redis service for shared API limits.
- Redis failures fail closed with HTTP 503 instead of silently downgrading to per-process protection.
- Retained the local in-memory limiter for development when `REDIS_URL` is unset.
- Added tests for atomic key/window arguments, local fallback and Redis outage behavior.

## 0.16.0 — 2026-12-23

- Added the versioned `nexora_core_smoke_v1` evaluation suite covering exact instruction following and arithmetic checks.
- Added a benchmark catalog endpoint and made built-in suite execution the default when no custom cases are supplied.
- Benchmark runs reuse the persistent model registry/history and retain case-level metrics only; the suite is an internal smoke benchmark, not an external standardized leaderboard.

## 0.15.0 — 2026-12-23

- Added optional OpenID Connect authorization-code SSO using Authlib discovery and signed, short-lived browser state sessions.
- Added verified issuer/subject linking, automatic viewer provisioning in a configured default workspace and verified-email-only linking to existing local accounts.
- Prevented OIDC from bypassing local TOTP: MFA-enabled accounts require an MFA-authenticated IdP `amr` claim.
- Added dashboard SSO entry point, URL-fragment session handoff, secure production HTTPS/session-secret checks and schema v9 identity links.
- Added tests for account linking, provisioning, MFA enforcement, callback token handling and session middleware.

## 0.14.0 — 2026-12-23

- Added optional `REQUIRE_EMAIL_VERIFICATION` policy for administrator-created users and new workspace owners; the one-time bootstrap administrator remains verified to avoid setup lockout.
- Added hashed, single-use 30-minute email verification tokens with a 60-second resend cooldown and non-enumerating request API.
- Blocked login until required email verification is complete; added verification request/confirm endpoints and dashboard email-link handling.
- Existing accounts migrate as verified; advanced SQLite schema to v8 and added identity/API/SMTP regression tests.

## 0.13.0 — 2026-12-23

- Added a tenant-scoped persistent AI model registry with provider/model/version uniqueness, metadata and admin-controlled enable/disable state.
- Added persistent evaluation-run history with pass rate, mean/p95 latency and per-case checks.
- Added registered-model evaluation using the selected provider model identifier; evaluation history stores case IDs/metrics only, not prompts or generated output.
- Added admin model registration/update APIs and operator evaluation APIs; advanced SQLite schema to v7.

## 0.13.0 — 2026-12-23

- Added a tenant-scoped persistent AI model registry with provider/model/version uniqueness, metadata and admin-controlled enable/disable state.
- Added persistent evaluation-run history with pass rate, mean/p95 latency and per-case checks.
- Added registered-model evaluation using the chosen provider model identifier; evaluation history stores case IDs/metrics only, not prompts or generated output.
- Added admin model registration/update APIs and operator evaluation APIs; advanced SQLite schema to v7.

## 0.12.0 — 2026-12-23

- Added configurable concurrent worker consumers (1–32 per process) using independent atomic SQLite queue claims and worker leases.
- Added optional Docker Compose worker profile with two consumers by default; worker containers share the API's local persistent data volume.
- Added concurrency regression tests and documented that SQLite multi-worker operation is same-host/local-volume only, not multi-host/NFS coordination.

## 0.11.0 — 2026-12-23

- Added email-based password recovery using 256-bit random tokens stored only as SHA-256 hashes.
- Reset tokens expire after 15 minutes, are single-use, and account requests are throttled with a 60-second cooldown.
- Successful password reset revokes every existing API session for the account.
- Added SMTP delivery settings, non-enumerating request/confirmation APIs and dashboard reset flow.
- Added regression tests for token hashing, expiry, cooldown, one-time use, email delivery and session revocation; advanced SQLite schema to v6.

## 0.10.0 — 2026-12-23

- Added bounded model-driven function calling for OpenAI Responses, Anthropic Messages and Gemini function declarations.
- AI agents can execute only explicitly registered tools that do not require operator approval; energy and robot tools remain excluded.
- Added allow-list selection, a five-call ceiling, argument/output size limits, sanitized provider errors and audit events for tool execution/failure.
- Added safe AI tool catalog and authenticated agent-run API with provider round-trip regression tests.

## 0.9.0 — 2026-12-23

- Added workspace records and tenant-scoped user administration with per-workspace last-admin safeguards.
- Routed application persistence to a separate SQLite database for each workspace; existing installations migrate into the default workspace.
- Bound authenticated API requests to their workspace and propagated workspace context through parallel workflow execution.
- Updated the durable worker to process queue tasks and recurring schedules across all workspaces.
- Added full-workspace backup/restore manifests and updated PowerShell scripts to back up and restore every tenant database.
- Added regression tests for cross-workspace data/user isolation and full tenant backup/restore; advanced SQLite schema to v5.

## 0.8.0 — 2026-12-23

- Added RFC 6238 TOTP MFA enrollment and verification with Fernet-encrypted secrets.
- Added one-time recovery codes stored only as hashes and consumed atomically.
- Enforced second-factor verification before issuing bearer sessions for MFA-enabled accounts.
- Added authenticated MFA setup/status/disable APIs and dashboard OTP/enrollment controls.
- Added tests for RFC TOTP vectors, encrypted storage, MFA challenges, recovery-code reuse prevention and API lifecycle.

## 0.7.0 — 2026-12-23

- Added a provider registry that reports model/configuration state without exposing credentials or claiming provider reachability.
- Added policy-ordered AI provider fallback; unconfigured providers are skipped and demo output is never silently substituted.
- Added bounded, operator-triggered provider evaluation with exact/contains/non-empty checks, latency measurements and privacy-preserving results.
- Added API endpoints for provider inventory, policy-routed generation and evaluation, with mocked regression tests.

## 0.6.0 — 2026-12-23

- Added Anthropic Messages API and Google Gemini generateContent adapters alongside OpenAI and Ollama.
- Added server-side provider credential/model configuration and provider-selection support in the API and dashboard.
- Added integration registry reporting for configured OpenAI, Anthropic and Gemini credentials.
- Added mocked adapter tests for request construction, response parsing, missing credentials and API routing.

## 0.5.0 — 2026-12-23

- Added SQLite schema v4 for persistent interval-based agent schedules and execution history.
- Added transactional, idempotent due-job enqueueing integrated into the standalone worker.
- Added schedule create/list/pause/resume/delete/history APIs with bounded intervals and approval checks.
- Skip missed schedule intervals instead of producing unbounded catch-up queues.
- Added tests for schedule persistence, due-job deduplication, pause/resume, deletion, approval and interval bounds.

## 0.4.0 — 2026-12-23

- Added one-time administrator bootstrap and multi-user login with PBKDF2-HMAC-SHA256 password hashing.
- Added expiring, revocable bearer sessions; only SHA-256 token hashes are persisted.
- Added admin-only user creation, role changes and account disable controls, with safeguards against removing the last active administrator.
- Added viewer/operator/admin API role enforcement and schema v3 migration for users and sessions.
- Added dependency-aware workflow DAG execution with bounded parallel branches, dependency validation and failure propagation.
- Added regression coverage for identity lifecycle, RBAC, session revocation, DAG scheduling and concurrency.

## Unreleased — Workflow DAG orchestration

- Added dependency-aware workflow DAGs with bounded parallel execution of independent branches.
- Added preflight validation for duplicate IDs, unknown/self dependencies and cycles before execution.
- Propagated failed/blocked dependencies as skipped steps while allowing independent branches to complete.
- Preserved legacy sequential behavior when `depends_on` is omitted and persisted ordered step results.


## Unreleased

- Added persistent SQLite schema migration history and a read-only schema status endpoint.
- Added automated tests for migration history persistence and API visibility.
- Added authenticated Prometheus-compatible HTTP request counters and latency histograms, with bounded route-template labels.
- Added tests for metric exposition, histogram buckets and path-identifier privacy.

## Unreleased

- Added verified SQLite restore with integrity and foreign-key checks, schema compatibility validation, temporary-copy verification and atomic replacement.
- Added a confirmation-gated Windows PowerShell restore script and automated restore tests.

## 0.3.0 — 2026-12-23

- Added SQLite persistence for research notes, digital-twin state/history, agent tasks, workflows and audit events.
- Added sequential multi-step agent workflows with per-tool approval checks and durable history.
- Added local echo, loopback-only Ollama and optional OpenAI Responses API providers.
- Added pure-Python quantum statevector simulation for up to 12 qubits and ideal Mach-Zehnder photonic simulation.
- Added DNA sequence, EEG band-power, IoT telemetry, spatial transform, circular orbit, LIF neuron and XRD d-spacing research modules.
- Added bounded robot motion simulation and static AST-based defensive source code audit.
- Added bearer-token API protection, configurable rate limiting and browser security headers.
- Added Windows setup/run/test/backup scripts and hardened Docker Compose deployment.
- Added CI validation for Python 3.11–3.13, Windows PowerShell and Docker image builds.

## Unreleased
- Added a SQLite-backed durable agent queue with transactional claims, cancellation and failed-task retry.


## Unreleased security and maintenance hardening

- Compare bearer tokens as UTF-8 bytes so non-ASCII input is rejected with HTTP 401 instead of raising a TypeError.
- Use one shared SQLite schema-version constant for runtime initialization and backup restore compatibility checks.
- Acquire an exclusive SQLite transaction before restore, abort on a busy database, and quarantine stale WAL/SHM sidecars around atomic replacement.
- Disable Swagger UI, ReDoc and OpenAPI schema exposure in production.
- Trust forwarded client IPs only when the direct peer matches the configured TRUSTED_PROXY_IPS allowlist.
- Add a restrictive Content-Security-Policy and move dashboard JavaScript to a same-origin external asset.
- Add regression tests for the above security and restore behaviors.


## Unreleased durable queue and migration improvements

- Added SQLite schema v2 migration for durable agent queue lease metadata.
- Added a standalone `nexora-worker` polling process with one-shot mode, graceful shutdown and configurable polling/lease intervals.
- Fence stale worker completions so an expired worker cannot overwrite a task claimed by another worker.
- Added atomic task claims, expiring worker leases, bounded retries and stale-worker completion fencing.
- Recover expired worker leases safely instead of requeuing every running task at process import.
- Added tests for legacy schema migration, lease expiry, retry limits and task retry API.
