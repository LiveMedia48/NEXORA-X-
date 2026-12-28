# Digital Twin, Simulation and Future Technology Intelligence

## Architecture

- Digital twins use workspace-scoped, append-only events in the existing SQLite research-note store. Each state synchronization carries a monotonically increasing version and supports optimistic concurrency through `expected_version`.
- History and replay reconstruct state from state-sync events. Telemetry samples are separately recorded with source identity and observation time; ingestion never sends commands to a device.
- The telemetry API is transport-neutral. MQTT, OPC UA, Modbus, serial and HTTPS drivers should publish normalized samples to this boundary only after their own authentication, schema and device qualification.
- Scenario execution is an allow-listed pure-function registry. The initial models are energy balance and bounded linear state-space simulation. Runs are immutable records; comparison reports numeric deltas and does not mutate either run.
- Future evidence stores source URL, publisher, type, optional excerpt and SHA-256 fingerprint. New evidence starts unverified. An administrator's explicit review creates a new immutable review event. A matching content hash proves byte equality only, not source authenticity or scientific correctness.
- Discovery and patent providers are Protocol contracts. This repository provides ingestion boundaries, not a claim that patent offices are being crawled. Provider adapters must use approved official endpoints, bounded HTTPS requests, disabled redirects, provenance identifiers and source terms.
- The live roadmap is derived from workspace technology records and lifecycle stages. It is a portfolio view, not an autonomous prediction or adoption decision.

## API

### Digital twins
- `GET /api/v1/digital-twins/{twin_id}`
- `PUT /api/v1/digital-twins/{twin_id}` — `twin_id`, JSON `state`, optional `expected_version`.
- `GET /api/v1/digital-twins/{twin_id}/history?after_version=0&limit=100`
- `GET /api/v1/digital-twins/{twin_id}/replay?version=2`
- `POST /api/v1/digital-twins/telemetry` — source, timestamp and finite numeric metrics.

### Simulation
- `POST /api/v1/simulation/scenarios/run` — kinds: `energy_balance`, `linear_state_space`.
- `GET /api/v1/simulation/scenarios/{scenario_id}/runs`
- `GET /api/v1/simulation/compare?left_run_id=...&right_run_id=...`

### Future intelligence
- `POST /api/v1/future/evidence`, `GET /api/v1/future/evidence`
- `POST /api/v1/future/evidence/{id}/review` — administrator only.
- `GET /api/v1/future/technologies/{id}/maturity-assessment`
- `POST /api/v1/future/discovery` — records provider results as unverified.
- `GET /api/v1/future/roadmap/live`

All endpoints inherit the existing API authentication, role enforcement and workspace context middleware.

## Hardware safety boundary

Simulation results always include `execution_mode=simulation_only` or `hardware_write=false`. No simulation API imports a hardware driver, accesses a device transport, changes a twin's physical device, or executes an approval. Telemetry is inbound-only. Physical actions remain in the separate hardware gateway and its approval lifecycle. A digital twin is a model, not proof of the real device's current state.

## Validation and limitations

The event log is append-only at the application level and uses the existing workspace-aware research-note persistence. SQLite remains the persistence backend; this is not a distributed event bus. Optimistic version checks protect sequential API callers, but high-concurrency deployments should move the version check and event append into one database transaction. Replay is bounded to 1,000 state events. Explicit Euler simulation remains step-size-sensitive and is not a certified solver. Evidence URL syntax and optional content hashes are checked locally; remote publisher identity is not fetched or cryptographically authenticated.
