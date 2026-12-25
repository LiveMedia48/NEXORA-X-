# NEXORA-X Multi-Computer Architecture

The first control-plane increment adds a tenant-scoped node registry, one-time enrollment credentials, authenticated heartbeats, host telemetry and a reconnecting client agent. It does not claim remote desktop control or arbitrary remote command execution.

The central server hosts FastAPI, identity, application storage, AI providers, knowledge services and the task queue. Client nodes run the optional heartbeat agent. Worker nodes may run the existing nexora-worker against the shared PostgreSQL queue. Hardware agents must be local to the computer physically connected to the device.

Administrators enroll nodes through POST /api/v1/distributed/nodes/enroll. The bearer token is returned once and only its SHA-256 digest is persisted. Nodes report to POST /api/v1/distributed/nodes/heartbeat. Inventory and revocation are workspace-scoped.

Direct Ethernet, LAN and Wi-Fi use the same HTTPS API. Remote access must use HTTPS behind a trusted reverse proxy or a private VPN. Never expose PostgreSQL, Redis or internal worker ports publicly. New network underlays can reuse the versioned API contract.

PR #79 provides a staged PostgreSQL application backend; SQLite identity/application adapters are not yet transparently replaced. PostgreSQL queue workers provide at-least-once execution and tasks must be idempotent. This increment does not implement offline write synchronization or workload migration.
