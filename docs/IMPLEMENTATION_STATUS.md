# Implementation status

This document separates code that runs locally from simulations, integration contracts and future work.

## Implemented and testable locally

- FastAPI backend, health endpoint, capability catalog and interactive API documentation.
- SQLite persistence for research notes, current digital-twin state plus append-only snapshot history, agent task records, sequential workflows and audit events.
- Agent task history survives service restarts; bounded task listing and task lookup endpoints.
- Permission-gated agent execution using explicitly registered local tools only. No arbitrary code execution, shell access or dynamic code loading.
- Optional bearer-token protection for every `/api/*` route when `API_ACCESS_TOKEN` is configured. Production mode refuses to start without a token.
- Environment-configurable SQLite path.
- Provider-neutral AI interface with local echo provider and optional OpenAI Responses API adapter using the operator's own `OPENAI_API_KEY`.
- Software-state digital twin snapshots; not connected to live industrial systems.
- Defensive configuration baseline checks over caller-supplied values; not vulnerability scanning or penetration testing.
- Deterministic energy-balance simulation.
- Robot command simulator; cannot operate physical hardware.
- Pure-Python ideal noiseless quantum statevector simulator for up to 12 qubits (H, X, Y, Z, CNOT); no hardware noise model or physical quantum backend.\n- DNA sequence base counts, GC content and reverse complement; not clinical interpretation.\n- IoT telemetry schema validation; no live device connector.\n- Right-handed 3D rigid-transform calculator; no XR headset runtime.\n- Ideal two-body circular Earth orbit calculator; no mission-grade perturbation model.\n- Discrete-time leaky integrate-and-fire neuron simulation.\n- Bragg-law XRD d-spacing calculator; no materials database or laboratory integration.
- Browser dashboard for status, catalog, AI test, twin state, agent tasks and simulations.
- Pytest suite and GitHub Actions CI workflow.

## Not yet production-complete

- Full identity lifecycle, multi-user accounts, password recovery, roles, tenant isolation and session management. The current bearer token is a single-operator API gate, not a multi-user identity system.
- Asynchronous distributed agent workers, parallel DAG execution, retries, scheduling, cancellation and worker isolation. Current workflows execute sequentially and synchronously.
- Full AI model lifecycle, provider adapters beyond the implemented optional OpenAI adapter, evaluation datasets and model governance.
- Real robotics drivers, safety-rated motion control, hardware interlocks and device certification.
- Full quantum simulation, quantum hardware provider connections and verified quantum algorithms.
- Real cybersecurity scanning, endpoint telemetry, SIEM, incident response and compliance certification.
- Live XR, BCI, biotechnology, space, IoT, edge-device and laboratory integrations.
- Production database migrations, backup/restore automation, encryption-at-rest policy, secrets vault, rate limiting, observability and load testing.
- Commercial license server / paid edition. AGPL-3.0-only community use is not gated by a key.
- Production deployment hardening, threat modeling and independent security review.

## Run modes and credential boundary

- Development mode with no `API_ACCESS_TOKEN`: convenient for localhost development only. Do not expose it to a public network.
- Any mode with `API_ACCESS_TOKEN`: all `/api/*` routes require an `Authorization: Bearer ...` header.
- Production mode: `API_ACCESS_TOKEN` is mandatory; the application refuses to start without it.
- Local echo provider, local API and simulations need no external key.
- Optional OpenAI integration requires the operator's own `OPENAI_API_KEY` in the server environment. Never put provider secrets in browser code or commit them to Git.
