# NEXORA-X Data Protection and Disaster Recovery

## Implemented backup engine

`nexora.storage.backup_engine.BackupEngine` adds tenant-scoped, content-addressed
file snapshots with full and incremental manifests, SHA-256 object verification,
AES-256-GCM encryption, HMAC-authenticated manifests, isolated restore staging,
explicit overwrite confirmation, and retention controls. The encryption key is an
external 32-byte key supplied by a KMS/secret manager; it is never written to the
backup repository. Preserve and test recovery of that external key separately.

Example:

```python
from nexora.storage.backup_engine import BackupEngine

engine = BackupEngine("/srv/nexora-backups", encryption_key=backup_key)
full = engine.create_backup(
    {"projects/project-a.zip": "/srv/nexora/projects/project-a.zip"},
    tenant_id="tenant_123",
)
engine.verify_backup(full["backup_id"], tenant_id="tenant_123")
incremental = engine.create_backup(
    {"projects/project-a.zip": "/srv/nexora/projects/project-a.zip"},
    tenant_id="tenant_123", mode="incremental", parent_id=full["backup_id"],
)
engine.restore_backup(
    incremental["backup_id"], "/srv/nexora-restore",
    tenant_id="tenant_123",
)
# Restore one prior version without replacing the whole workspace:
engine.restore_file(
    full["backup_id"], "projects/project-a.zip", "/srv/recovered/project-a.zip",
    tenant_id="tenant_123",
)
```

Incremental manifests are complete logical snapshots that reference deduplicated
content-addressed objects; they do not depend on a chain of incremental deltas for
restore. Objects are created exclusively and never overwritten. The local immutable
flag applies read-only filesystem permissions and blocks application retention
deletion; it is only defense in depth, not provider-enforced WORM. For ransomware
resistance, replicate encrypted backups to a separately administered account and
enable object-lock/compliance retention at the storage provider. Keep backup
credentials separate from production credentials.

## Existing database protection

- SQLite: use `backup_database` and `restore_database` in
  `nexora.storage.maintenance`; online snapshots use SQLite's backup API and
  restore validates integrity, foreign keys and schema before atomic replacement.
- Multi-workspace SQLite: `backup_all_workspaces` /
  `restore_all_workspaces` in `nexora.storage.workspace_maintenance` include
  the central identity database and workspace databases. Its optional AES-256-GCM
  archive uses a passphrase-derived key; recovery requires that passphrase.
- PostgreSQL: `backup_postgres`, `verify_postgres_backup` and
  `restore_postgres` in `nexora.storage.postgres_backup` use custom-format
  `pg_dump` / `pg_restore`. Restore is destructive and requires explicit
  confirmation. A logical dump is not WAL archiving or PITR.

## RPO/RTO and recovery limitations

RPO <= 1 minute and critical-service RTO <= 15 minutes are targets, not measured
guarantees. They require WAL archiving or an equivalent continuous log stream,
a tested standby/failover topology, independent off-site storage, key availability,
network capacity, and workload-specific restore drills. This commit does not
claim PostgreSQL PITR, automated cross-region failover, provider Object Lock,
continuous backup scheduling, or a verified 15-minute full-site recovery.

Recommended operational policy:
- Critical PostgreSQL: configure `archive_mode=on`, durable `archive_command`,
  continuous WAL shipping, base backups, and regular `pg_verifybackup` checks.
- SQLite: schedule online snapshots and off-host encrypted copies; SQLite WAL
  files must not be copied independently of a consistent snapshot.
- Verify every backup by reading and hashing all objects, and perform isolated
  database/application restore drills.
- Monitor backup age, last verification, storage growth, replication lag,
  restore outcomes, and measured RPO/RTO.
- Keep encryption keys and recovery metadata in a separate KMS/secret manager;
  perform periodic key-recovery exercises.
- Do not treat replicas as backups: logical deletion and ransomware can replicate.

## Tenant and scope boundaries

The new engine rejects cross-tenant incremental parents and restore requests.
Callers must supply only files belonging to the selected tenant. The existing
workspace backup continues to cover the central identity database plus all
workspace databases as one system-level recovery set. The new generic engine
does not automatically discover AI memory, vector databases, knowledge graphs,
hardware profiles, or cloud object stores; register each source through an
explicit export/snapshot adapter and include its consistency metadata.
