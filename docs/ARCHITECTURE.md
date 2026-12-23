# NEXORA-X Architecture

## Current executable components

- `nexora.main`: FastAPI application.
- `nexora.technology_catalog`: technology roadmap metadata.
- `nexora.research.notes`: in-memory research notes (prototype; data resets on restart).
- `nexora.agents.permissions`: allow-list and explicit approval gate.
- `nexora.agents.runtime`: local task submission registry; no model execution or real-world device control.
- `nexora.simulation.scenarios`: deterministic educational energy-balance model.
- `nexora.integrations.registry`: provider metadata and required environment-variable declarations; no live provider calls.
- `nexora.security.audit`: bounded in-memory audit events (prototype; not durable storage).

## Planned production components

Persistent database and migrations; authenticated users and role-based access; encrypted secret vault; model adapters; queue workers; multi-agent planning and execution; robotics/XR/BCI hardware adapters; quantum provider adapters; digital-twin runtime; dashboard frontend; observability; deployment manifests; and end-to-end security testing.

## Safety boundaries

Agent tasks are permission-gated. Unknown tools are denied. Real-world actuation must require operator approval, device-specific safety interlocks and an independently reviewed integration. Simulation outputs are educational and must not be used as engineering guarantees.
