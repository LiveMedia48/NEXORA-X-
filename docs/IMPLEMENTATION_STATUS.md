# NEXORA-X implementation status

Last updated: 2026-12-24 · Package version: 0.49.0

This page describes the actual behavior present in the repository. "Implemented" means a local function or API exists and is covered by automated tests; it does not imply a live connection to external equipment or a certified engineering model.

## Added in 0.38.0–0.41.0 — implementation present; automated verification pending

The following code and APIs have been added after the last fully documented baseline. Automated tests were intentionally deferred; these items must not be interpreted as CI-verified or production-certified until the pending test and integration pass is completed.

- OpenAI-compatible chat-completions provider for operator-configured local and hosted endpoints. Public endpoints require HTTPS; plain HTTP is loopback-only; redirects are blocked; response size is bounded. Configuration does not prove endpoint reachability.
- Append-only, user-scoped knowledge graph entities and relations with one-hop subgraph retrieval. Uses existing SQLite research-note storage, not a dedicated graph database.
- SQLite-backed vector retrieval using caller-supplied embeddings and exact cosine similarity, bounded to 5,000 indexed records per search. No embedding model or approximate-nearest-neighbour engine is bundled.
- Continuous-time linear state-space simulator using explicit Euler integration, bounded dimensions and steps. It is a numerical model primitive, not a validated solver or safety-critical controller.
- Workspace-scoped research source records with URL/publisher provenance, SHA-256 content fingerprints, claims linked to evidence, and append-only administrator assessments. URLs are recorded but not crawled; assessments are human review records, not automated fact verification.

## Added in 0.42.0 — implementation present; automated verification pending

- Optional `nexora-extension-run` CLI for signed extensions in Docker/Podman containers with a digest-pinned preloaded image, no network, read-only mounts, dropped Linux capabilities, no-new-privileges, unprivileged UID, CPU/memory/PID/time limits and bounded JSON I/O. The optional stdio JSON-lines capability broker mediates explicitly granted memory, research, simulation, AI-inference and read-only hardware-inventory methods; outbound networking and physical writes remain unavailable to extensions. The OCI runtime and host kernel remain trusted; in-process vendor drivers are not sandboxed by this runner.
- Dashboard panels are wired to the authenticated APIs for knowledge graph, research sources/claims, vector retrieval and state-space simulation. OpenAI-compatible gateway is selectable in the AI panel.
- Research source detail endpoint returns the stored evidence excerpt to authorized workspace members.

Deterministic tests cover manifest/grant validation and broker method boundaries. Actual OCI execution still requires a digest-pinned image and an installed Docker/Podman runtime; physical hardware and external providers remain deployment dependencies.

## Added in 0.43.0–0.44.0 — implementation present; automated verification pending

- Provider-neutral text embeddings for OpenAI, Ollama, Gemini and OpenAI-compatible embeddings endpoints. Text ingest and query APIs connect these embeddings to named per-user vector indexes. The default backend remains exact SQLite cosine similarity; this is not an ANN-scale vector database. Provider calls transmit text externally or to the configured local model.
- Bounded model-driven function calling is now implemented for OpenAI Responses, Anthropic Messages, Gemini, Ollama chat and OpenAI-compatible Chat Completions. The runtime retains the five-call ceiling, allow-listed tools, excludes approval-required physical actions, records audit events, and disables redirects/bounds provider response sizes.
- Dashboard controls expose multi-provider AI tool-agent runs, safe tool discovery, and provider-backed vector ingest/search.

Automated regression tests cover provider adapters and tool-call policy. Provider compatibility, model availability, embedding dimensions and costs still require deployment-level verification.

## Added in 0.45.0 — implementation present; automated verification pending

- Vector memory now supports SQLite exact search by default and an optional operator-managed Qdrant REST backend. Qdrant collections are partitioned by named index, dimensions and embedding provider/model, with owner filters on every search. Qdrant must be provisioned, secured and backed up separately.
- Text vector documents now record their embedding provider/model. Text queries are rejected when the selected embedding provider/model does not match the named index, preventing silent comparisons across incompatible vector spaces. Manually supplied vectors remain available through the explicit vector API.
- Saved digital-twin snapshots can supply a `state_vector` to the state-space simulator; simulation is read-only and does not update the saved snapshot or control hardware.
- Dashboard includes the multi-provider AI tool-agent panel. Ollama and OpenAI-compatible providers use their respective chat tool-call protocols with the same safe-tool allow-list and call ceiling.

Automated regression coverage includes SQLite/Qdrant vector adapter contracts; live Qdrant service provisioning and availability remain deployment checks.

## Added in 0.46.0 — implementation present; automated verification pending

- Dashboard now exposes personal memory create/list/recall, evidence-gated technology evolution, future roadmap/technology transitions, patent record triage, AI model registry/evaluation, and the previously added graph/vector/research/simulation controls.
- Corrected memory list ownership to match the user ID used by memory creation and recall.

API regression tests cover memory ownership and evolution workflows; browser-driven dashboard end-to-end validation remains a separate deployment/UI verification task.

## Added after 0.47.0 — implementation present; automated verification pending

- Added bounded Crossref and arXiv publication discovery through fixed HTTPS API endpoints, with redirect blocking, response-size limits, normalized bibliographic metadata and abstracts.
- Added explicit import of a selected publication into the workspace-scoped research evidence registry, preserving connector provenance.
- Added dashboard search/import controls. Search results remain unverified references until human review; no claim is automatically marked scientifically valid.

Automated tests for this discovery connector and its dashboard integration remain pending.

## Added in 0.48.0 — implementation present; verification status

- Crossref and arXiv discovery use fixed HTTPS endpoints, disabled redirects, 2 MiB response caps, bounded query/result limits and normalized source metadata. XML DTD/entity declarations are rejected.
- Selected search results can be imported into the workspace evidence registry with Crossref/arXiv provenance. AI tool agents can invoke the same connectors through a read-only tool capped at five results; inputs are validated again inside the tool handler.
- Native OpenAI, Anthropic, Gemini and Ollama generation requests use a shared bounded HTTP client with redirects disabled, explicit timeouts, prompt/model validation and sanitized errors.
- Administrator-only provider probes make one fixed minimal generation request, record latency/error class and do not return generated output. Provider probes may incur API usage charges.
- Added deterministic tests for Crossref/arXiv normalization and parsing, Qdrant request contracts, provider transport and AI tool-agent publication search.

The 0.48.0 release CI run passed the configured Linux/Python, Windows, container, Redis, PostgreSQL queue and SQLCipher jobs. Live Crossref/arXiv service reachability, provider credentials/model access and live Qdrant availability remain deployment checks.

## Added in 0.49.0 — implementation present; automated verification passed

- Signed OCI extensions can use an explicit stdio JSON-lines host capability broker. Each per-run grant must be declared in the signed manifest; the verified artifact is copied to a staging directory and rehashed before the host-owned SDK is injected.
- Brokered methods cover user-scoped knowledge recall/write, workspace-scoped research source read, bounded state-space simulation, workspace-scoped policy-routed AI inference, read-only hardware inventory and pending two-person hardware approval requests.
- Hardware approval requests require an active, verified workspace operator or administrator, validate the configured device and operation allow-list, reject secret-like payload keys, expire after 15 minutes and create a pending approval only. A different workspace administrator must review it; no physical command is executed by the extension.
- Outbound networking and direct hardware writes remain unavailable to extensions. The runner caps input/output, RPC line and total sizes, 50 broker calls, one hardware approval request per run and wall-clock execution time.
- CI passed on Python 3.11/3.12/3.13, Windows, container build/smoke, Redis, PostgreSQL queue, SQLCipher and the 14-domain reference-gateway integration. Security workflow passed.

Live extension execution still depends on an operator-provisioned digest-pinned OCI image and installed Docker/Podman runtime. Actual vendor hardware operations still require real devices, vendor-specific profiles and separate two-person approval.

## Implemented and testable locally

### Platform foundation
- Docker API containers can load Pydantic settings from read-only `/run/secrets` files; environment variables take precedence. Optional HashiCorp Vault KV v2 startup loading supports HTTPS, namespace headers, bounded timeouts, an explicit key allow-list and environment/file precedence. Vault tokens are supplied out-of-band; secret values are never logged. Other cloud secret-manager providers are not implemented.
- FastAPI application, health endpoint, capability catalog, interactive OpenAPI documentation and browser dashboard.
- SQLite storage for research notes, digital-twin current state and timestamped snapshot history, agent tasks, dependency-aware workflow DAGs and audit events.
- SQLite schema version and applied migration history are tracked in a dedicated `schema_migrations` table and exposed through a read-only status endpoint. Schema v14 adds durable, atomic two-person hardware approval records with expiry and one-time execution state.
- Verified SQLite backup and restore: integrity and foreign-key checks, the shared live schema-version constant, temporary-copy verification, exclusive-lock refusal and atomic replacement. WAL/SHM sidecars are quarantined before replacement. Restore remains an offline operation and must be run with the server stopped.
- Environment-based configuration, one-time administrator bootstrap, PBKDF2 password hashing, expiring/revocable API sessions and bearer-token authentication.
- Workspace/tenant isolation: each workspace has a separate SQLite application database; authenticated API requests are bound to the user's workspace; user provisioning and role changes are workspace-scoped.
- Workspace provisioning creates an isolated workspace and its first administrator. The standalone worker iterates all workspaces for queued and scheduled tasks.
- Password recovery: optional SMTP delivery, non-enumerating request responses, 15-minute single-use hashed tokens, per-account cooldown and revocation of all existing sessions after reset.
- Optional email verification: `REQUIRE_EMAIL_VERIFICATION=true` requires verified email for admin-created accounts and new workspace owners; 30-minute single-use hashed tokens, 60-second resend cooldown and generic request responses. Bootstrap admin and pre-existing users remain verified.
- Optional OpenID Connect SSO: Authlib discovery, authorization-code flow with signed short-lived state cookie, verified-email account linking, default-workspace viewer provisioning and MFA-claim enforcement for accounts with local TOTP enabled.
- Optional workspace-scoped SCIM 2.0 Users and Groups provisioning: dedicated service token, least-privilege viewer provisioning, verified-email-only same-workspace linking, filtered pagination, active/displayName patch, deactivation/session revocation, group discovery and membership lifecycle, plus optional explicit externalId-based group-to-role allow-list mapping with transactional role recomputation and last-admin protection. Schema v11 stores external identities and group memberships.
- Full-workspace backup/restore includes the central identity database, each existing tenant database and a validated manifest; PowerShell backup/restore scripts use this format.
- Optional RFC 6238 TOTP MFA with Fernet-encrypted secrets, one-time hashed recovery codes, MFA-enforced login and authenticated enrollment/disable APIs. Requires a persistent `MFA_ENCRYPTION_KEY` backup.
- Production mode refuses to start without a configured API token.
- Browser security response headers including Content-Security-Policy; dashboard JavaScript is served as a same-origin external asset without inline event handlers.
- Configurable per-client API rate limiting (default 120 requests per minute); optional Redis atomic sliding-window backend shares counters across API replicas and fails closed with 503 on Redis failure. Without `REDIS_URL`, the limiter remains process-local. X-Forwarded-For is honored only from explicitly configured trusted proxy IPs/CIDRs.
- Production mode disables Swagger UI, ReDoc and the OpenAPI schema endpoints; startup validation enforces the API token before serving traffic.
- Authenticated Prometheus-compatible HTTP request counters and latency histograms, labelled by route template to avoid exposing path identifiers.
- `/ready` readiness endpoint runs SQLite quick-integrity and foreign-key checks and returns HTTP 503 when the database is unhealthy; `/health` remains a lightweight liveness check. Metrics are process-local; aggregate collection across multiple workers requires an external metrics backend or scraping each worker.
- Windows PowerShell setup, run and test scripts. A bounded read-only HTTP load-test CLI validates HTTP(S) targets, caps request/concurrency/timeout values, reports status and latency percentiles, and never sends mutating methods.
- Docker image runs as a non-root user; Compose binds to localhost, uses a persistent database volume and requires a production API token. API and worker containers use read-only root filesystems, drop all Linux capabilities, prohibit privilege escalation and enforce CPU, memory and PID limits; the worker explicitly runs as UID/GID 10001. Redis also has bounded CPU, memory and PID resources.

### AI and agent execution
- Local echo provider for connectivity tests (not a language model).
- Optional local Ollama model provider restricted to loopback URLs.
- OpenAI Responses API, Anthropic Messages API and Google Gemini generateContent adapters using operator-supplied server-side credentials.
- Provider registry reports model/configuration state without revealing credentials; reachability is explicitly marked unknown until a real call succeeds.
- Policy-ordered AI fallback skips unconfigured providers, records sanitized attempt outcomes and never silently substitutes the local echo demo.
- Bounded model-driven function calling for OpenAI Responses, Anthropic Messages and Gemini; only allow-listed registered tools without an approval requirement are exposed, with a five-call ceiling, input/output size bounds and audit events.
- Operator-triggered evaluation runs bounded user-supplied cases with non-empty, exact-match and contains checks plus latency measurements; prompts and generated text are not retained in the evaluation report.
- Tenant-scoped model registry stores provider/model/version metadata and enabled state; persistent evaluation history records pass rate, mean/p95 latency and per-case checks without persisting prompts or generated outputs. A versioned `nexora_core_smoke_v1` suite provides repeatable exact instruction-following and arithmetic smoke checks. Model lifecycle stages (development/candidate/production/retired) are evaluation-gated, admin-controlled and audited; production replacement is transactional per provider. Runtime provider attempts record privacy-preserving success/failure/latency events, and model health compares same-suite evaluation pass rates for basic drift alerts.
- Allow-listed agent tools; no arbitrary shell, code execution or dynamic module loading.
- Per-tool permission checks and explicit approval for selected actions.
- Multi-user roles (admin/operator/viewer), admin-only user provisioning/role changes/account disable, role-based API method access and last-active-admin safeguards. The initial administrator can be bootstrapped once; raw session tokens are not stored.
- Dependency-aware agent workflow DAGs with up to 10 steps, bounded parallel branches, cycle detection, dependency-failure propagation, per-tool approval checks and persistent workflow history.
- Durable SQLite-backed agent queue with atomic worker claims, expiring worker leases, bounded retry attempts, stale-worker completion fencing, queued cancellation and failed-task retry. Optional PostgreSQL queue backend adds transactional FOR UPDATE SKIP LOCKED claims across worker hosts, workspace-scoped task visibility, leases, retries, cancellation and completion fencing. PostgreSQL stores queue data only; tenant application records and identity remain SQLite.
- Persistent interval-based scheduled agent jobs with bounded intervals, pause/resume/delete, transactional due-job enqueueing, unique schedule occurrence records and run history. Each worker enqueues due schedules before claiming tasks.
- Bounded concurrent worker consumers (1–32 per process) and an optional Docker Compose worker profile; atomic SQLite leases allow multiple same-host worker processes to share a local persistent database volume.
- Agent tools include capability lookup, energy simulation, DNA sequence analysis, orbit calculation, XRD d-spacing, quantum statevector simulation, robot simulation, EEG band-power estimation, spatial transforms, IoT telemetry validation and LIF neuron simulation.

### Research and simulation domains
- Energy balance calculator.
- Bounded 2D robot motion simulator; no physical robot control.
- Ideal noiseless pure-Python quantum statevector simulator for up to 12 qubits with H, X, Y, Z and CNOT gates; no physical quantum backend or noise model.
- DNA base counts, GC content and reverse complement; not clinical interpretation.
- Offline EEG frequency-band power estimator; not medical interpretation and not a live BCI headset connection.
- IoT telemetry payload validation; no live device connector.
- Right-handed 3D rigid-transform calculator; no XR headset runtime.
- Ideal two-body circular Earth orbit calculator; excludes mission-grade perturbations.
- Discrete-time leaky integrate-and-fire neuron and ideal lossless Mach-Zehnder photonic interferometer simulators.
- Bragg-law XRD d-spacing calculator; no materials database or laboratory integration.
- Defensive configuration baseline checks over supplied values; not a vulnerability scanner or penetration test.
- Digital-twin state snapshots and history; no live industrial sensor connection.

### Physical hardware transport and vendor-driver framework
- Added operator-configured device registry for all 14 technology domains; startup and device listing do not scan, probe or connect to equipment.
- Added transport drivers for Modbus TCP, SCPI over TCP, MQTT, OPC UA, serial newline-delimited JSON, HTTPS JSON, Bluetooth LE GATT, CAN bus, OSC over UDP, Art-Net ArtDMX, sACN E1.31 and MIDI output (optional pro-av domain).
- Added vendor extension-point loading through the `nexora.hardware.drivers` Python entry-point group.
- Added device inventory, capabilities, explicit health-check and operation APIs. Hardware authorization is workspace-scoped for every role; admin privileges do not bypass tenant boundaries. Physical writes require `allow_writes=true` and a durable two-person approval: requester and reviewer must be different users, the reviewer must be a workspace administrator, only that reviewer can execute, approvals expire after 15 minutes and can execute once. Inline `approved=true` is rejected. Modbus/OPC UA/SCPI/MQTT/serial write paths have bounded values and allow-lists.
- Device endpoints and device lists are operator configuration only; API callers cannot register arbitrary destinations. Remote HTTP device APIs require HTTPS and out-of-band tokens. MQTT/OPC UA/serial protocols require device-specific network and firmware setup.
- Optional hardware dependencies are installed with `pip install -e '.[hardware]'`. The vendor extension point allows manufacturer SDK adapters to be packaged separately.
- This is a tested transport framework, not proof of compatibility with a specific manufacturer/model. Device-specific register maps, OPC UA node IDs, SCPI command sets, serial firmware contract and safety interlocks must be supplied and validated for each actual unit.

### Configurable external technology bridge layer
- Added a server-side outbound bridge registry for robotics, quantum, BCI, XR, IoT, laboratory instruments, space telemetry, SIEM/cybersecurity, biotechnology, advanced materials, energy systems, digital twins and advanced computing (14 domain gateways).
- Bridge destinations and bearer credentials are operator-configured through environment variables; API callers cannot choose arbitrary URLs or paths.
- Remote gateways require HTTPS; plain HTTP is accepted only for loopback development or exact operator-allow-listed private gateway hostnames (the optional Compose simulation overlay allow-lists only its own internal gateway service). Redirects are disabled, requests have bounded timeouts, and secrets are never returned by status APIs.
- Each provider exposes an allow-list of operations. Device-affecting operations (robotics/IoT submission, XR sessions, BCI streaming and spacecraft commands) require an explicit approval flag and the normal operator-authenticated API path.
- Dashboard now includes gateway discovery, per-domain operation input, JSON payload submission and an explicit approval checkbox; the API still enforces operator authentication and operation allow-lists.
- Remote gateways must provide a bearer token; non-2xx responses, redirects, non-JSON payloads and connection failures are rejected. Invalid optional gateway configuration is reported without taking down the status endpoint.
- Bridge protocol: JSON POST to `/v1/<operation>` on an operator-managed gateway, with `X-NEXORA-Provider` identifying the domain. An authenticated local reference gateway is included for end-to-end protocol testing; it returns explicit simulation-only results and never executes physical operations. Run `nexora-reference-gateway` with `NEXORA_REFERENCE_GATEWAY_TOKEN` set to a random secret of at least 32 characters, then point a loopback bridge URL and matching token at it. Vendor-specific gateways/drivers must still translate the contract to real SDKs and enforce physical interlocks.

### Local reference gateway
- Authenticated reference gateway service validates provider/operation allow-lists and bearer tokens.
- An optional Docker Compose overlay connects all 14 provider domains to the reference gateway over a private container network; CI validates both base and simulation Compose configurations.
- All responses explicitly state `mode=simulation`, `hardware_connected=false`, and `executed=false` so test traffic cannot be mistaken for physical execution.
- End-to-end contract tests cover missing configuration, invalid tokens, provider/operation rejection and simulation semantics.

## Production integrations still requiring external systems

- SAML 2.0 SP endpoints and strict signature/request-state validation are implemented; production validation against the operator's real IdP, certificate rotation and IdP-specific attribute mapping still require that tenant's metadata and test assertions. SCIM group-to-role mapping is supported through an operator-managed allow-list, not arbitrary IdP claims. Generic OIDC SSO and SCIM Users provisioning are implemented but require operator-supplied IdP and SCIM credentials.
- Full multi-host application-storage and identity migration (the PostgreSQL backend currently distributes the task queue only; tenant application data and identity remain SQLite). Arbitrary untrusted code execution is intentionally not exposed by the built-in tool registry; third-party vendor drivers are trusted installed packages and run in-process, so only reviewed plugins should be installed. Compose workers are container-hardened with resource limits and dropped capabilities.
- External standardized benchmark compatibility, statistically powered quality baselines and full production model monitoring/alert delivery. OTLP trace/metric export is implemented, but collector deployment and alert rules are operator responsibilities. Current health signals are local to each workspace database and are not statistically powered. The built-in `nexora_core_smoke_v1` suite is a small internal smoke benchmark, not a broad standardized benchmark.
- Generic physical transport drivers cover Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON, HTTPS JSON, Bluetooth LE GATT and CAN bus across the 14 core domains, plus optional OSC UDP, Art-Net ArtDMX, sACN E1.31 and MIDI output in the pro-av domain, with a vendor SDK plugin interface and reference firmware. Serial commands require a per-device command allow-list; MQTT topics are checked at path-segment boundaries; BLE GATT characteristics and CAN transmit arbitration IDs are explicitly allow-listed. Exact manufacturer/model register maps, GATT payload contracts, CAN message databases (DBC), headset runtimes, BCI protocols, certified safety interlocks and hardware-in-the-loop validation still require the actual device specifications.
- Quantum hardware accounts/providers and hardware-noise models; connect them through an operator-managed quantum gateway.
- Authorized cybersecurity scanning, endpoint telemetry, and SIEM/incident-response vendor gateway configuration.
- XR headset runtimes, specialized BCI acquisition protocols, advanced biotech/lab instrument command profiles and spacecraft ground-segment adapters still require vendor-specific plugins/gateways; generic industrial transports are implemented.
- Live database encryption-at-rest is now optional through SQLCipher for the central identity and per-workspace SQLite databases, with an offline verified migration utility. Deployments that do not set DATABASE_ENCRYPTION_KEY remain on standard SQLite. Centralized secrets management includes optional HashiCorp Vault KV v2. Optional centralized OTLP tracing and metrics export is implemented; collector deployment and alert rules remain operator tasks. Load testing and independent security review remain deployment tasks. Redis-backed distributed API rate limiting is implemented; distributed worker coordination is available through the optional PostgreSQL queue backend; application data and identity remain on SQLite and are not horizontally shared. SQLite schema migrations are already versioned and tracked; additional migration tooling may be needed if the storage backend changes.
- Commercial licensing service, if a separate proprietary edition is developed. AGPL-3.0-only community use is not license-key gated.

## Security and credential boundary

- Development mode without `API_ACCESS_TOKEN` is for localhost only.
- When `API_ACCESS_TOKEN` is set, API requests accept either the configured master bearer token or a valid user session token. The one-time `/api/v1/auth/bootstrap` and `/api/v1/auth/login` routes are public; bootstrap closes permanently after the first administrator is created.
- Production mode requires `API_ACCESS_TOKEN`; the token must be at least 32 characters.
- `API_ACCESS_TOKEN` is an optional master/service credential. User sessions are separate, stored as SHA-256 token hashes, expire after `SESSION_TTL_HOURS`, and can be revoked.
- MFA enrollment requires `MFA_ENCRYPTION_KEY`; preserve the same key across restarts and backups. Losing it prevents decrypting enrolled authenticator secrets. Recovery codes are displayed once and stored only as hashes.
- Local simulations need no external API key.
- Ollama requires an operator-installed local server and model.
- OpenAI requires the operator's own `OPENAI_API_KEY` on the server. Never put provider secrets in browser code or commit them to Git.
- Docker Compose binds to `127.0.0.1`. Public hosting requires a correctly configured TLS reverse proxy and additional operational controls; see [DEPLOYMENT.md](DEPLOYMENT.md).


## Future technology and patent intelligence (new in feature branch)

- Adaptive 2026–2051 roadmap endpoint, explicitly extensible beyond the planning horizon.
- Workspace-scoped technology discovery records with maturity labels and HTTPS evidence sources.
- Append-only lifecycle event history: discovered, analyzed, validated, simulated, approved, integrated, deprecated or rejected.
- Validation and simulation transitions require evidence references; approval and integration require an approval reference and admin role at the API boundary.
- Manual patent metadata registration with jurisdiction, filing/priority dates, ownership, status, application/publication/grant identifiers, license metadata and a clearly marked filing-date-plus-20-year estimate.
- Conservative patent triage endpoint; it explicitly does not determine freedom-to-operate, validity, infringement or legal status.
- Records are stored as append-only events in the existing workspace-scoped research-note store. No transition installs code or sends hardware commands.

### Remaining external validation for this module

- Patent-office data ingestion from authoritative WIPO/EPO/USPTO/IP India and other jurisdictional sources still requires approved API/data access, source-specific adapters, rate limits and provenance checks.
- Patent legal status, claim scope, ownership, term adjustments, annuities, licensing and freedom-to-operate require authoritative register verification and qualified legal review.
- Evidence references and approval references are governance metadata, not cryptographic signatures or proof of scientific validity. Production-grade signed approvals and independent sandboxed plugin execution remain separate work.


### Universal physical connectivity adapters (0.36.0)

- Added generic TCP JSON and UDP JSON network transports for operator-configured Wi-Fi/Ethernet devices. TCP uses bounded newline-delimited JSON request/response; UDP is one-way and never claims delivery confirmation.
- Added Bluetooth Classic RFCOMM for devices that explicitly expose SPP/RFCOMM, alongside the existing BLE GATT driver.
- Added USB HID report transport with explicit VID:PID, report-length and write-report allow-lists; existing USB serial support remains available through serial-json.
- Added read-only UVC video capture metadata for webcams and HDMI-to-USB capture devices, behind explicit capture opt-in. HDMI itself is not a generic command protocol; direct display output, CEC and EDID require separate OS/vendor adapters.
- Added opt-in OS audio input RMS metering for USB sound cards and audio interfaces. No playback or tone generation is exposed by this adapter.
- Added deterministic mock tests for configuration validation, TCP/UDP behavior, approval gates, Bluetooth address configuration, USB HID identity and audio/video privacy opt-ins.
- Optional runtime packages are isolated in the hardware extra. Startup performs no discovery, pairing, scanning or capture.
- Remaining per-device work: manufacturer SDKs, proprietary protocol profiles, exact HID report schemas, Bluetooth pairing flows on platform-specific stacks, HDMI CEC/EDID/display routing, video capture formats, and hardware-in-the-loop validation require actual models and vendor documentation.

- Added `nexora-hardware-discover` to inventory local network interfaces, serial ports, USB HID and OS audio devices without commands. BLE advertisement scanning and UVC device opening require separate explicit CLI flags; the discovery tool never pairs, writes, captures audio or reads video frames.
