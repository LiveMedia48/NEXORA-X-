# Centralized Security Monitoring and Remote Audit

## Implemented in this increment

A tenant-scoped ingestion API validates signed security events from registered
distributed nodes and writes them to a local append-only SQLite ledger. Each
event receives a server UTC receive timestamp and is linked into a SHA-256
hash chain. Duplicate event IDs are acknowledged idempotently. Sequence
collisions are rejected; late sequence arrivals are stored and flagged.
SQLite triggers reject ordinary UPDATE and DELETE statements.

Clients can submit events only. There is no client API for reading, changing,
or deleting central audit records. Authenticated dashboard users can read
events only within their own workspace.

## Device authentication

The event endpoint uses the per-node enrollment token and requires a
certificate fingerprint registered by a workspace administrator. The
X-NEXORA-Client-Cert-SHA256 header is trusted only when the TCP peer is in
TRUSTED_PROXY_IPS. The TLS gateway must validate the complete client
certificate chain, validity, key usage and revocation status, strip inbound
copies of that header, and inject the verified SHA-256 fingerprint. Never
expose the application listener directly to untrusted clients in this mode.

Production requires NEXORA_REQUIRE_CLIENT_MTLS=true. The event is signed
using HMAC-SHA256 with the per-node token. This detects payload tampering;
event IDs and sequence numbers provide idempotency and replay/collision
controls.

## Checkpoints and independent archive

Ed25519 checkpoints are available when NEXORA_AUDIT_CHECKPOINT_KEY is set to
a 32-byte hex-encoded private seed. In production, provision it from an HSM,
KMS or independently administered secret store, not from client devices or
the repository. Export signed checkpoints to a separate trust domain.

An archive outbox is recorded for every event and signed checkpoint. Deploy the separate write-only receiver using the nexora-audit-archive command
on a different host or trust domain. Set NEXORA_AUDIT_ARCHIVE_HOST,
NEXORA_AUDIT_ARCHIVE_PORT, NEXORA_AUDIT_ARCHIVE_DB and
NEXORA_AUDIT_ARCHIVE_TOKEN on that host. On the Main Server set
NEXORA_AUDIT_ARCHIVE_URL to the receiver HTTPS endpoint
(/v1/archive/records) and NEXORA_AUDIT_ARCHIVE_TOKEN to the same write-only
credential. The sender uses an idempotency key and HMAC signature, disables
redirects, and retains failed deliveries for retry. The receiver exposes no
record read/delete API. Protect the archive token as a write-only credential
and provision the checkpoint seed separately.
This increment does not claim
that remote immutable archival is already deployed. Configure a separately
administered archive receiver/object store with write-only credentials,
provider-enforced retention lock/Object Lock, independent encryption keys,
monitoring and tested restoration. Local SQLite triggers and hash chaining
do not protect against an attacker with root access to the Main Server.

## Telemetry boundaries

This API stores telemetry supplied by endpoint agents; it does not infer
telemetry unavailable from the OS or configured provider. Windows Security
Event Log, Linux audit/journald and macOS Unified Logging need OS-specific
adapters and permissions. File integrity, EDR, firmware and network visibility
depend on installed providers, OS policy, sensor permissions and hardware.

## API

- POST /api/v1/security/nodes/{node_id}/certificate — admin certificate binding.
- POST /api/v1/security/nodes/events — signed client event submission.
- GET /api/v1/security/events — workspace-scoped event query.
- GET /api/v1/security/integrity — workspace hash-chain verification.
- POST /api/v1/security/checkpoints — admin signed checkpoint creation.
- POST /api/v1/security/archive/flush — administrator retries pending remote archival.

Tests here are simulation/unit tests, not an endpoint-security validation,
mTLS gateway qualification, penetration test or WORM recovery drill.


## Endpoint agent setup

Install the package with its standard project dependencies, then configure
NEXORA_SERVER_URL, NEXORA_NODE_TOKEN, NEXORA_CLIENT_CERT, NEXORA_CLIENT_KEY,
NEXORA_CA_BUNDLE and NEXORA_SECURITY_SPOOL_KEY. The spool key must be a
64-character hex encoding of 32 random bytes; provision it from the operating
system secret store or TPM-backed mechanism rather than source control. Run
nexora-security-agent as a dedicated least-privilege service account. The
agent uses an encrypted SQLite spool and bounded retry backoff while offline.


The independent receiver has its own append-only SQLite ledger and hash chain.
For production evidence preservation, place its database on separately
administered storage and replicate it to provider-enforced immutable object
storage or offline media. A second service on the same host is not an
independent recovery boundary.
