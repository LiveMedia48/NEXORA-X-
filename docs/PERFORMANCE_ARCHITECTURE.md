# NEXORA-X Adaptive Performance Architecture

## Scope

This module provides a low-overhead foundation for predictable responsiveness on constrained computers and scalable worker hosts. It does not claim zero latency. It avoids import-time hardware scans, background polling threads, unbounded queues and mandatory heavyweight monitoring dependencies.

## Current implementation

- nexora.performance.resource_manager detects CPU count and physical memory on demand.
- psutil is optional. When unavailable, Windows uses GlobalMemoryStatusEx and POSIX systems use sysconf where supported. Unknown metrics remain null; they are never fabricated.
- Adaptive defaults select Low Resource, Balanced, High Performance or Emergency from installed and available memory. Other named profiles are available for explicit future policy wiring.
- BoundedWorkQueue provides non-blocking admission and rejects overflow instead of silently growing memory usage.
- Agent workflow parallelism is now clamped by both detected CPU count and the selected resource profile.
- Standalone agent workers choose an adaptive concurrency default; an explicit `--concurrency` setting remains an operator override.
- AI generation uses a condition-based admission gate sized from the active profile. Requests beyond capacity receive HTTP 503 with `Retry-After: 1`; active requests are allowed to finish when the profile changes.
- GET /api/v1/performance/resources returns a read-only resource snapshot and selected profile budgets. It is protected by existing API authentication middleware.
- The dashboard requests this endpoint on demand. No periodic polling is enabled by default.

## Profile defaults

| Profile | Workers | Queue capacity | Concurrent AI | Inactive refresh |
|---|---:|---:|---:|---:|
| Low Resource | 1 | 32 | 1 | 60 s |
| Balanced | 2 | 128 | 1 | 30 s |
| High Performance | 4 | 512 | 2 | 15 s |
| Maximum Throughput | 8 | 2048 | 4 | 10 s |
| Server | 8 | 4096 | 4 | 10 s |
| Battery Saving | 1 | 32 | 1 | 90 s |
| Emergency | 1 | 8 | 1 | 120 s |

These are policy defaults, not a promise that every workload can safely use these limits. A deployment must wire each worker pool and model scheduler to the profile before the values control execution.

## Integration boundaries and next stages

1. Connect profile budgets to database pools using explicit configuration and graceful reload semantics.
2. Add frontend route-level code splitting, lazy module activation, tab suspension and request cancellation in the dashboard architecture.
3. Add bounded, low-cardinality per-module telemetry and benchmark p50/p95/p99 on named hardware.
4. Add platform-specific GPU/NPU telemetry adapters only where vendor APIs are available and verified.
5. Add distributed capability-aware scheduling with per-node quotas, network-latency measurements and worker isolation.

Security monitoring and durable audit ingestion must not be disabled to save resources. Under pressure, prioritize critical security events and apply backpressure; do not silently drop audit records.

## Verification

Run pytest -q tests/test_performance.py and the full CI matrix. Benchmarks must record hardware, OS, Python version, workload, warm-up and measurement window. No benchmark numbers are claimed by this document.


## Additional runtime integrations

- PostgreSQL queue connections use an optional `psycopg-pool` pool when the `pool` extra is installed. Its maximum size defaults to the local resource manager's bounded worker limit (capped at 16); direct connections remain the fallback. The resource endpoint reports pool status and configured maximum.
- SQLite connections intentionally remain short-lived per operation rather than held in a shared pool. SQLite serializes writes; a shared pool adds lifecycle and thread-affinity complexity without creating multi-writer throughput.
- `GET /api/v1/performance/accelerators` reports accelerator telemetry only where an installed adapter can verify it. NVIDIA NVML support is optional; other GPU/NPU vendors can register adapters. Generic NPU state remains Unknown until an adapter provides evidence.
- `POST /api/v1/performance/benchmark` runs a bounded host microbenchmark covering SHA-256 CPU throughput, in-memory copy throughput, and a 1 MiB temporary-file fsync. It reports local measurements, not cross-machine rankings or application-wide latency.
- The dashboard uses a light neutral theme, category tabs that preserve hidden section form state, text filtering, and browser-native off-screen content rendering. No background polling is introduced.
- Distributed workers share the optional PostgreSQL queue using transactional `FOR UPDATE SKIP LOCKED` claims and fenced leases. Each node independently limits worker count from local resources. This is distributed queue scheduling, not cluster-wide GPU-aware placement or global quota enforcement.


## Dashboard request lifecycle

- Startup performs only the lightweight system status and capability-catalog reads.
- External gateway and physical hardware inventory/approval reads are deferred until their sections approach the viewport.
- Read-only requests are associated with the initiating section and aborted if the user filters that section out. Mutating requests are deliberately not auto-aborted because the server may already have committed the operation.
- This reduces unnecessary initial network traffic and avoids stale read responses during navigation. It is not route-level JavaScript code splitting.

 
## Cluster-wide PostgreSQL worker quota

Set POSTGRES_QUEUE_MAX_WORKERS to an integer from 1 to 4096 to cap the number of simultaneously leased, unexpired tasks across every workspace and every host using the same PostgreSQL queue. The claim transaction obtains a PostgreSQL advisory transaction lock before counting active leases and claiming a task, so competing workers cannot race past the configured cap. The setting is optional; when unset, existing per-node adaptive concurrency behavior is unchanged. The cap is global to the shared queue database, not a GPU-aware placement policy or per-tenant fairness scheduler.

 
## Cross-node resource telemetry

When PostgreSQL queue mode is enabled, each worker process publishes a resource heartbeat at most once every 15 seconds. Heartbeats contain the node identifier, CPU/memory snapshot, adaptive profile and local worker limit; they expire after 45 seconds, so disconnected nodes disappear from the live view. GET /api/v1/performance/cluster/nodes is administrator-only. The endpoint is read-only and does not provide remote process control, GPU placement, or per-tenant quotas.
