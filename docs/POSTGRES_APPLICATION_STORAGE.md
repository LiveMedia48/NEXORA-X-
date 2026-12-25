# PostgreSQL Application Storage and Distributed Deployment

## Current state and boundary

NEXORA-X currently has two distinct persistence paths:

- `nexora/storage/sqlite.py` is the existing application store for research, twins,
  audit records, schedules and the local task queue.
- `nexora/security/identity.py` is the existing SQLite identity store.
- `nexora/agents/postgres_queue.py` is a separate PostgreSQL distributed queue.

The PostgreSQL queue does **not** make application records or identity data distributed.
The new `PostgresApplicationStore` is an explicit PostgreSQL application-data backend
for tenant-scoped records, and `sqlite_migration.py` provides a resumable, checksummed
staging import of all legacy SQLite tables. Imported rows are preserved in
`nexora_legacy_rows`; they are not automatically activated as normalized live records.
The current `SQLiteStore` and `IdentityStore` adapters are still the active application
adapters. Production cutover requires table-specific backfill into the normalized
application/identity schema and complete API parity before PostgreSQL can become the
sole source of truth.

## PostgreSQL application backend

Install the PostgreSQL pool extra and configure `DATABASE_URL` in a secret manager:

```bash
pip install -e '.[dev]'
```

Use `PostgresApplicationStore(DATABASE_URL)`, run `migrate()` once as a deployment
migration job, and share the pool within each API/worker process. To stage a SQLite
source safely (including SQLCipher when its key is configured), call
`migrate_sqlite_database(path, store, workspace_id=..., source_label=...)`
after migrations have been applied and the target workspace exists. The import is
idempotent and never overwrites a conflicting row. Each request or job
must enter `transaction(workspace_id)`; it sets a transaction-local tenant context.
The database enforces row-level security (RLS) as defense in depth.

Create a dedicated runtime role that is not a superuser and does not have
`BYPASSRLS`. The migration role owns schema changes; runtime roles receive only the
minimum DML grants. Never use the database owner role in the application. Verify
RLS behavior using the actual runtime role, not a superuser (superusers bypass RLS).

## Migration and rollback discipline

1. Take and verify a backup; test restore into an isolated database.
2. Apply additive PostgreSQL migrations under the advisory lock.
3. Use `migrate_sqlite_database()` from `nexora.storage.sqlite_migration` for each
   central/workspace SQLite file. It copies every table into tenant-scoped JSONB
   staging rows in bounded transactions, preserves BLOB values, records checksums,
   and is resumable. A changed source row with an existing primary key is rejected.
   Record row counts and checksums per table.
4. Run source/target reconciliation and tenant-isolation tests.
5. Enable dual-read comparison, then controlled writes/cutover only after the
   application and identity adapters are ported.
6. Keep SQLite read-only during the rollback window. Roll back traffic first; never
   assume a reverse migration can recreate data deleted after cutover.

Migration checksums are immutable. A changed migration must receive a new version.
The built-in rollback requires explicit destructive confirmation because migration
1 drops the objects it created.

## SQLite and SQLCipher

SQLite remains supported for local/single-instance deployments. The existing
`nexora/storage/database.py` selects SQLCipher only when
`DATABASE_ENCRYPTION_KEY` is configured and the SQLCipher module is installed;
otherwise it uses standard SQLite. A configured key is verified by opening the
database schema, but this does not encrypt an already existing plaintext database.
Use `nexora-db-encrypt` offline, stop all processes, and retain a tested backup
before conversion. SQLCipher encrypts SQLite files; it does not encrypt PostgreSQL.

For PostgreSQL use TLS with certificate verification, encrypted storage volumes,
managed key rotation, least-privilege credentials, and encrypted off-host backups.

## Backup and restore

`nexora.storage.postgres_backup` wraps `pg_dump` custom-format backups and
`pg_restore` archive verification/restoration. Install PostgreSQL client tools.
Restore is destructive and requires explicit confirmation. Run a scheduled backup
plus periodic isolated restore drills; a successful dump alone is not proof of
recoverability.

SQLite backups continue to use `nexora.storage.maintenance`.

## Queue, workers and Redis

The PostgreSQL queue remains a queue only. It coordinates claims with
`FOR UPDATE SKIP LOCKED`; workers discover pending workspace IDs from the shared queue
and renew leases while tools execute. Expired leases receive bounded exponential
backoff and terminal attempts are failed. Completion is rejected after lease expiry.
Workers should use bounded concurrency and jobs must be idempotent because leases
provide at-least-once delivery, not exactly-once side effects. Monitor expired leases,
retries and dead-lettered tasks. Audit events and identity workspace enumeration remain
on the existing SQLite path until their adapters are migrated; therefore this is not
yet a complete multi-instance application deployment.

`RedisRateLimiter` uses a single Lua script and Redis server time for atomic
sliding-window decisions shared across replicas. It is optional; do not silently
fall back to per-process counters in a deployment that requires a global limit.
Use Redis persistence/HA according to the cache/coordination durability requirement.

## Multi-instance topology

- After the existing application and identity adapters are ported and parity-tested, multiple API replicas can share PostgreSQL application storage and Redis.
- Worker replicas share the PostgreSQL queue.
- SQLite mode is single-instance/local only; do not mount one SQLite file over
  multiple hosts as a distributed database.
- Run migrations as a one-shot deployment job, not independently on every replica.
- Use connection-pool budgets: total pool max sizes across replicas must stay below
  the PostgreSQL connection budget, reserving capacity for maintenance and failover.

## Operational acceptance gates

Before enabling a PostgreSQL production cutover, add/complete adapter parity tests
for all current `SQLiteStore` and `IdentityStore` methods, migration/backfill tests
against a representative copy, RLS tests under the runtime role, concurrent request
and rollback tests, and restore drills. External PostgreSQL/Redis availability and
failover behavior must be tested in the target deployment environment.
