# Implementation status

This document distinguishes working local code from integration contracts and roadmap items.

## Implemented in this repository

- FastAPI backend, health and capability endpoints.
- In-memory research notes and audit events; permission-gated local agent runtime with explicit registered tools, execution results and task lookup.
- SQLite persistence primitives for research notes and digital-twin snapshots.
- Provider-neutral AI interface with local echo and optional OpenAI Responses API adapter.
- Digital-twin state snapshots in SQLite (software state only).
- Defensive configuration baseline checks over caller-supplied values (not vulnerability scanning).
- Deterministic energy-balance simulation.
- Robot command simulator that cannot operate physical hardware.
- Quantum gate-sequence validator; it does not calculate a quantum statevector.
- Browser dashboard for status, catalog, local AI test, twin state, agent tasks and safe simulations.
- Pytest suite and GitHub Actions CI workflow.

## Not yet implemented / requires separate engineering

- Production-grade identity, authentication, authorization, multi-tenant isolation and session management.
- Durable queue, distributed multi-agent orchestration, tool sandboxing and model evaluation.
- Full quantum simulator, quantum hardware provider connections and real robotics drivers.
- Real cybersecurity scanning, SIEM integrations, incident response and compliance certification.
- Live XR, BCI, biotechnology, space, IoT, edge-device and laboratory integrations.
- Production database migrations, backups, encryption-at-rest policy and operational monitoring.
- Commercial license server / paid edition. AGPL-3.0-only community use is not gated by a key.
- Production deployment hardening, threat modeling, independent security review and load testing.

## Credential boundary

The local echo provider, local API and simulations need no external key. The optional OpenAI adapter requires the operator's own OPENAI_API_KEY in the server environment. Never place provider secrets in browser code or commit them to Git.
