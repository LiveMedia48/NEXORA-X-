# NEXORA-X architecture

## Runtime

- `nexora.main`: FastAPI application, production token gate, per-client API rate limiting, browser security headers, request instrumentation and separate liveness/readiness endpoints.
- `nexora.observability`: thread-safe, bounded-memory Prometheus counters and latency histograms; route-template labels avoid recording request identifiers.
- `nexora.api.routes`: validated HTTP API surface for agents, research, AI providers, security and simulations.
- `nexora.config`: environment-based settings; credentials are represented as secret settings and are not returned by APIs.
- `nexora.dashboard`: browser-based control center served by the backend.

## Persistence

- `nexora.storage.sqlite`: SQLite schema initialization, WAL mode, schema version guard, applied migration history and persistence for research notes, current digital-twin state, twin history, agent tasks, workflows and audit events.
- `nexora.storage.maintenance`: safe SQLite backup and integrity-check CLI.
- Windows backup entry point: `scripts/backup.ps1`.

## AI and agents

- `nexora.ai.providers`: local echo test provider, loopback-only Ollama provider and optional OpenAI Responses API adapter.
- `nexora.agents.tools`: explicit registry of bounded local tools.
- `nexora.agents.permissions`: per-tool allow-list and operator approval policy.
- `nexora.agents.runtime`: synchronous task execution with durable task records and audit events.
- `nexora.agents.orchestrator`: sequential workflows of up to 10 steps, per-step permission checks, stop-on-failure and persistent workflow history.

Agent code never evaluates submitted Python or runs arbitrary shell commands. The static source audit parses source text into an AST and applies heuristic rules without executing it.

## Research domains

- `nexora.biotech`: basic DNA sequence statistics and reverse complement.
- `nexora.bci`: offline EEG frequency-band estimation using a windowed DFT.
- `nexora.edge_iot`: timezone-aware telemetry payload validation.
- `nexora.spatial`: right-handed 3D rigid-transform composition.
- `nexora.space`: ideal two-body circular Earth orbit estimates.
- `nexora.advanced_computing`: leaky integrate-and-fire neuron and ideal Mach-Zehnder photonic simulations.
- `nexora.materials`: Bragg-law XRD d-spacing calculation.
- `nexora.hardware.simulators`: bounded robot motion simulation and pure-Python quantum statevector simulation.
- `nexora.digital_twin`: timestamped software-state snapshots.
- `nexora.simulation`: deterministic educational energy-balance model.
- `nexora.cybersecurity`: configuration baseline and AST-based source audit.
- `nexora.integrations.registry`: metadata for optional external provider integrations; registry entries do not imply a live connection.

## Request flow

1. The API middleware applies rate limiting and, when configured, bearer-token authentication.
2. Pydantic request models validate basic structure and input bounds.
3. Domain functions validate their own numeric, semantic and resource constraints.
4. Persistent writes go through the SQLite store.
5. API request counters and latency histograms are updated using route templates; metrics are exposed at the authenticated `/api/v1/metrics` endpoint.
6. Agent execution checks permissions before invoking a registered tool.
7. Task, workflow and security-relevant outcomes are recorded in SQLite audit history.

## Deployment

- Windows local development uses PowerShell scripts and binds to localhost.
- Docker Compose uses a non-root container, read-only root filesystem, persistent SQLite volume, required API token and localhost-only port binding.
- Public hosting requires TLS termination, proxy-level rate limiting, monitoring, protected backups and a deployment-specific security review.

## Safety boundaries

Simulators and calculators are idealized research tools, not safety-certified engineering systems. Physical robotics, XR, BCI acquisition, quantum hardware, laboratory instruments, mission systems and live IoT devices require their own vendor SDKs, drivers, device safety interlocks, authorization and validation before connection.


## Agent workflow DAG execution

Agent workflows accept up to 10 named steps with dependency edges. A step becomes runnable only after all dependencies complete successfully. Independent roots (or branches) are executed concurrently with a bounded pool of four workers. Failed or approval-blocked dependencies cause descendants to be marked as skipped; independent branches can still finish. Unknown dependencies, duplicate IDs, self-dependencies and cycles are rejected before any tool executes. When `depends_on` is omitted, the API preserves the previous sequential workflow behavior by linking the step to its predecessor. Workflow definitions and ordered results remain persisted in SQLite.
