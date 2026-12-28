# NEXORA-X Core Architecture (2026–2036)

## Purpose
NEXORA-X is a long-lived technology ecosystem. The core owns stable contracts, plugin dependency ordering, lifecycle, event delivery, resource budgets, API compatibility and observability boundaries. Technology domains remain replaceable modules. This roadmap accommodates AI/AGI research, robotics, quantum and advanced computing, biotechnology, cybersecurity, space systems, edge AI, spatial computing and digital twins. It does not imply that future technologies or physical integrations are already implemented or validated.

## Architectural rules
1. Domain modules depend on core contracts; core never imports domain implementations.
2. AI providers, databases, queues, hardware transports and external services are adapters behind stable interfaces.
3. Vendor request/response objects do not cross provider boundaries; use provider-neutral request/response contracts.
4. Plugins declare identity, semantic version, core API version, dependencies and capabilities.
5. Capability grants are explicit; a signed manifest alone is not authorization.
6. Startup failure is isolated to that plugin and its dependency branch.
7. Plugin/provider work has concurrency limits, bounded queues and deadlines.
8. Major API versions denote breaking contracts; minor versions are additive.
9. Shutdown follows reverse dependency order with bounded deadlines.
10. Hardware/high-impact actions require operator policy, explicit approval and device-specific safety validation.

## Logical architecture
~~~mermaid
flowchart TB
 API[Versioned API / CLI / UI] --> APP[Composition Root]
 APP --> CORE[Core Contracts]
 CORE --> REG[Plugin Registry + Dependency DAG]
 CORE --> LIFE[Lifecycle + Health + Recovery]
 CORE --> BUS[Bounded Event Bus]
 CORE --> BUDGET[Concurrency / Resource Budgets]
 REG --> PLUGINS[Technology Plugins]
 PLUGINS --> ADAPTERS[Ports and Adapters]
 ADAPTERS --> AI[AI / Model Providers]
 ADAPTERS --> DATA[Storage / Queue / Vector]
 ADAPTERS --> DEV[Hardware / Edge / Robotics]
 ADAPTERS --> EXT[Research / Labs / Space]
 CORE --> OBS[Logs / Metrics / Traces / Audit]
~~~

## Lifecycle
~~~mermaid
stateDiagram-v2
 [*] --> registered
 registered --> starting
 starting --> running
 starting --> failed
 failed --> degraded: dependent plugin
 running --> degraded: health failure
 running --> stopping
 degraded --> stopping
 stopping --> stopped
 stopping --> failed: shutdown error
~~~

## Plugin contract
A plugin exposes a stable ID and semantic version, supported core API version, required/optional dependencies, declared capabilities, configuration schema, initialize/context, health and shutdown operations. Cross-domain communication uses versioned contracts and events. The existing OCI extension runtime remains the stronger process/container isolation boundary. In-process plugins are trusted code and are not sandboxed.

## Provider-independent AI
The core defines AIProvider, AIRequest and AIResponse. Adapters translate these contracts to vendor APIs. Routing, governance, evaluation, retries, fallback and model selection remain policy concerns above adapters. Credentials remain in server-side secret stores. Future hosted, local, edge, multimodal and scientific model providers require concrete adapters, capability declarations, evaluation suites and security review.

## API and schema evolution
- Keep existing /api/v1 routes stable for additive changes.
- Introduce /api/v2 only for deliberate breaking changes and operate both versions during a documented migration window.
- Use explicit schemas and contract tests; add optional/defaulted fields where safe.
- Publish deprecation headers and a removal date before retiring a version.
- Version plugin contracts independently from plugin package versions.

## Reliability and recovery
- Isolate exceptions at plugin boundaries and log structured failure details.
- Health checks are bounded and side-effect free.
- Retry only idempotent operations; use idempotency keys for external writes.
- Use circuit breakers and exponential backoff with jitter for unstable providers.
- Never retry safety-critical hardware commands automatically without protocol-level idempotency guarantees.
- Durable work remains in the existing queue/storage subsystem. The new in-process event bus is not durable messaging.

## Resource and scale model
Use per-plugin/provider concurrency budgets, bounded queues, deadlines, cancellation propagation and payload limits. Process-local semaphores and event queues do not provide cross-host limits. Horizontal scaling still requires shared durable storage/queue, distributed coordination, idempotency and deployment-level observability.

## Technology extension map
| Domain | Extension boundary |
|---|---|
| AI / AGI | Provider adapters, agent contracts, evaluation and governance |
| Robotics | Device adapters, simulation, approval and safety interlocks |
| Quantum | Backend adapters, job contracts, simulator/hardware qualification |
| Biotechnology | Scientific schemas, lab adapters, provenance and validation |
| Cybersecurity | SIEM/EDR adapters, signed rules, least-privilege response actions |
| Space | Telemetry adapters, mission schemas and deterministic simulation |
| Edge AI / IoT | Edge runtime, offline queue, sync, device identity and policy |
| Digital twins | Versioned state models, event streams and provenance |
| Spatial / XR | Coordinate/frame contracts, sensor adapters and capability negotiation |

## Dependency and import-cycle policy
- Core imports only standard-library modules and other core contracts.
- Domain packages may depend on core; core must not import domain packages.
- Avoid module-level network clients and hardware connections.
- Use composition-root dependency injection.
- Run import-graph checks in CI before introducing cross-domain imports.
- Resolve cycles with contracts, events or adapters, not late-import workarounds.

## Operational limitations
This is an incremental architecture foundation. The new lifecycle manager, event bus and resource budgets are explicit primitives; they are not yet wired into every legacy FastAPI route, worker, provider or hardware driver. Existing API and execution paths remain intact. Full production adoption requires staged lifespan integration, characterization tests, distributed resource controls and deployment-specific recovery procedures.
