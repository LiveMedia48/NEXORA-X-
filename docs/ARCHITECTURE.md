# NEXORA-X architecture

## Product boundary

NEXORA-X is a modular, self-hosted research and orchestration platform. The repository provides working local software services, bounded simulators and optional API adapters. A module name or integration-registry entry is not evidence that an external device is connected. No subsystem is represented as AGI, certified engineering software, medical software, a penetration-testing suite, or flight/industrial control.

## Application runtime

- `nexora.main`: FastAPI application factory, production token gate, rate limiting, trusted-proxy handling, browser security headers, request instrumentation, dashboard assets and liveness/readiness endpoints.
- `nexora.api.routes`: validated REST surface for identity, workspace administration, research, AI, agent tasks/workflows/queues/schedules, security, simulations and domain calculators.
- `nexora.config`: environment-backed settings; secret values are not returned by API responses.
- `nexora.dashboard`: same-origin browser dashboard; its JavaScript is separately served under the content-security policy.
- `nexora.technology_catalog`: capability inventory exposed to the API and agent tools.

## Identity, security and tenancy

- `nexora.security.identity`: one-time administrator bootstrap, PBKDF2 password hashes, expiring/revocable sessions, workspace-scoped users and roles, account disable, recovery tokens, email verification and OIDC identity linking.
- `nexora.security.mfa`: RFC 6238 TOTP with encrypted secrets and one-time recovery codes.
- `nexora.security.oidc`: OIDC discovery and authorization-code flow with signed short-lived session state.
- `nexora.security.email`: optional SMTP delivery for recovery and verification; production links require HTTPS and SMTP must use TLS or SSL.
- `nexora.security.audit`: persistent audit events.
- `nexora.security.baseline` and `nexora.cybersecurity.code_audit`: defensive configuration checks and heuristic AST source review; neither is a vulnerability scanner or penetration test.
- `nexora.storage.tenancy`: request/worker context selects a workspace; tenant application data is stored in a separate SQLite database per workspace.
- SCIM 2.0 Users and Groups routes are workspace-scoped and use a dedicated service token. Optional group-to-role mapping is an explicit server-side allow-list.

## AI and agent execution

- `nexora.ai.providers`: deterministic local echo connectivity demo, loopback-only Ollama adapter, OpenAI Responses API, Anthropic Messages API and Gemini generateContent adapters.
- `nexora.ai.model_registry`, `governance.py`, `benchmarks.py` and `observability.py`: tenant-scoped model metadata, evaluation history, small internal smoke benchmarks, evaluation-gated lifecycle transitions and privacy-preserving runtime health signals.
- `nexora.ai.tool_agent`: bounded provider function-calling loop; only registered tools not requiring operator approval are exposed, with call and payload limits.
- `nexora.agents.tools`: explicit local tool registry; no arbitrary shell, Python execution or dynamic module loading.
- `nexora.agents.permissions`: per-tool policy and explicit operator approval.
- `nexora.agents.runtime`: synchronous execution plus durable queue submission, lease-based worker claims, retry/cancel handling and task history.
- `nexora.agents.orchestrator`: dependency-aware workflow DAGs with cycle checks, bounded parallel branches, approval enforcement and persistent history.
- `nexora.agents.worker`: standalone multi-consumer worker that iterates workspaces and processes queued and scheduled tasks.
- Scheduled jobs use transactional occurrence records to avoid duplicate enqueueing when workers share a supported local SQLite volume.

## Persistence and observability

- `nexora.storage.sqlite`: versioned SQLite schema and migration history; research notes, digital-twin state/history, agent tasks/workflows/schedules, model metadata/evaluations and audit data.
- `nexora.storage.database`: common SQLite/SQLCipher connection factory; optional live database encryption uses an operator-managed key shared by API and workers.
- `nexora.storage.maintenance`, `workspace_maintenance` and `encryption`: integrity-checked backup/restore, full-workspace archives, optional authenticated encryption for backup archives and offline SQLCipher conversion.
- `nexora.observability`: bounded in-process Prometheus counters and latency histograms.
- `/health` is liveness; `/ready` checks database integrity and foreign keys; authenticated `/api/v1/metrics` exposes process-local metrics.

## Research and simulation domains

- `nexora.simulation`: deterministic energy-balance calculator.
- `nexora.hardware.simulators`: bounded software robot-motion simulator and ideal pure-Python quantum statevector simulator (up to 12 qubits).
- `nexora.hardware.drivers`: opt-in Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON and HTTPS JSON transports plus a Python vendor-driver entry-point; device configs are operator-controlled and no auto-discovery occurs.
- `nexora.digital_twin`: timestamped software-state snapshots and history.
- `nexora.biotech`: DNA sequence statistics and reverse complement, not clinical interpretation.
- `nexora.bci`: offline EEG frequency-band estimator, not a live headset connection or medical interpretation.
- `nexora.edge_iot`: telemetry schema/value validation, not a device connector.
- `nexora.spatial`: right-handed 3D rigid-transform calculations, not an XR runtime.
- `nexora.space`: ideal two-body circular Earth-orbit estimates, not mission-grade astrodynamics.
- `nexora.materials`: Bragg-law XRD d-spacing calculator, not a laboratory integration.
- `nexora.advanced_computing`: educational leaky integrate-and-fire and ideal lossless Mach-Zehnder simulations.
- `nexora.integrations.registry`: reports optional provider configuration; it does not establish provider reachability or physical connectivity.

## Request and execution flow

1. The application middleware applies client-IP rate limiting, trusted-proxy rules, authentication and security headers.
2. Pydantic models reject malformed, oversized or non-finite request values where applicable.
3. Domain functions enforce their own physical bounds and resource limits.
4. Authenticated requests are bound to a workspace context before tenant-scoped storage access.
5. Agent requests are checked against role and tool permissions before registered handlers execute.
6. Queue workers claim tasks using expiring leases; completion is fenced against stale workers.
7. Security-sensitive actions and execution outcomes are written to the audit store.

## Deployment topology and constraints

- Windows development uses the PowerShell setup, run, test, backup and restore scripts.
- Docker Compose provides a non-root API container, private Redis-backed API rate limiting, persistent SQLite storage, read-only root filesystem and localhost-only binding.
- SQLite queue coordination is supported for same-host processes sharing a local persistent volume. SQLite on network filesystems and multi-host queue coordination are not supported.
- Multi-host deployment requires a server database/queue architecture and deployment-specific implementation; Redis currently backs API rate limiting, not the durable task queue.
- Public hosting requires TLS termination, a correctly configured trusted reverse proxy, protected secrets/backups, monitoring, resource limits and an independent security review.

## External integrations that require operator systems

Real robotics, quantum hardware, BCI acquisition, XR headsets, edge/IoT devices, biotech/materials laboratory instruments, spacecraft telemetry, SIEM/endpoint monitoring and identity-provider production tenants require authorized vendor SDKs, credentials, device-specific safety interlocks, network access and validation. Generic transport drivers now exist for common industrial protocols, but each physical model still requires its verified register map, node identifiers, serial firmware contract, SCPI command set or vendor plugin. The current repository supplies local calculations/simulators or generic identity/API adapters where stated; it does not claim those external systems are live.

## Verification

The CI pipeline runs the automated pytest suite on Python 3.11, 3.12 and 3.13, a live Redis integration test, Docker Compose validation and production-container authentication smoke tests, plus Windows setup/test/backup checks. The security workflow runs Bandit, pip-audit, CodeQL security-extended analysis and pull-request dependency review. Passing CI verifies the tested code paths, not production readiness or physical-device safety.
