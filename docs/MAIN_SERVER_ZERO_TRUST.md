# NEXORA-X Protected Core: Zero-Trust Integration Notes

## Security boundary

The Main Server is a protected control plane. Client computers are untrusted
workload endpoints. Client traffic must terminate at an authenticated API
gateway; never expose SSH, RDP, database listeners, container sockets, secret
stores, backup controls, or host administration interfaces to client networks.

## Application policy engine

`nexora.security.zero_trust.ZeroTrustEngine` provides persistent primitives
for device-certificate enrollment/revocation, tenant-bound device identity,
session revocation, one-time nonce replay protection, role/action checks,
risk thresholds, and explicit approval for privileged operations.

This is a policy component, not a complete deployment by itself. The current
FastAPI middleware must not be described as enforcing certificate-bound
sessions merely because this module exists. A production integration must:

1. Terminate mutual TLS at the gateway or ASGI server and validate the full
   certificate chain, validity, key usage, revocation status and trust roots.
2. Strip client-supplied identity headers at the edge. Forward the verified
   certificate fingerprint only over an authenticated, private proxy-to-app
   channel whose source is allow-listed.
3. Bind the authenticated subject, tenant, device, certificate fingerprint
   and existing NEXORA session to the engine on every protected request.
4. Keep enrollment, device revocation, session registration and approval
   endpoints on a separate administrator-only control plane.
5. Persist the policy database on protected storage, encrypt disks/backups,
   restrict file permissions, and back it up independently.
6. Put the API, database, management plane and backup plane in separate
   network segments with default-deny firewall rules. The application cannot
   create those network boundaries by itself.

## FastAPI enforcement integration

The API middleware now has an opt-in, fail-closed mTLS gateway enforcement mode.
Set these environment variables on the API process:

- `NEXORA_ZERO_TRUST_ENFORCE_MTLS=true`
- `TRUSTED_PROXY_IPS=10.20.0.10/32` (replace with the exact gateway address/CIDR)
- `NEXORA_MTLS_PROXY_TOKEN` to a random secret of at least 32 characters
- Optionally set `NEXORA_ZERO_TRUST_DATABASE_PATH`; by default the policy database
  is created beside `DATABASE_PATH`.

When enforcement is enabled, the application accepts the verified certificate
fingerprint only when the TCP peer is in `TRUSTED_PROXY_IPS` and the proxy
authentication header matches `NEXORA_MTLS_PROXY_TOKEN`. The gateway must:

1. Require and validate client certificates (trusted CA, chain, validity,
   extended/key usage, and revocation) before forwarding a request.
2. Remove any inbound `x-nexora-client-cert-sha256` and
   `x-nexora-proxy-auth` headers supplied by clients.
3. Set `x-nexora-client-cert-sha256` to the SHA-256 fingerprint of the
   certificate it actually verified, and set `x-nexora-proxy-auth` to the
   configured proxy secret.
4. Reach the API only over a private, firewall-restricted network using an
   encrypted upstream (mTLS or a protected Unix-domain socket). The API listener
   must not also be reachable directly from untrusted client networks.

The middleware then resolves the fingerprint to an enrolled device, checks
workspace/tenant equality, atomically binds the existing NEXORA bearer session
to that device on first use, and evaluates device/session/role policy on every
protected API request. A session cannot silently migrate to another device.
Device revocation invalidates all policy sessions bound to that device.
Sensitive administrator operations (user/role administration, workspace
creation, AI provider probing, research assessments, technology governance and
model lifecycle changes) are classified as `manage`. These operations now use
a persistent two-person approval control plane:

1. An authenticated operator or administrator submits the exact HTTP method,
   API path and JSON payload to `POST /api/v1/security/approvals`.
2. A different administrator approves or rejects it through
   `POST /api/v1/security/approvals/{approval_id}/decision`. The approver's
   authenticated session must have completed MFA within the previous five
   minutes; stale or non-MFA sessions cannot approve.
3. The approving administrator repeats the exact operation with
   `x-nexora-approval-id: <approval_id>`. The middleware compares the method,
   path, workspace and canonical JSON payload digest, then consumes the grant
   atomically before the route executes. Grants expire after 10 minutes and
   cannot be reused, retargeted, cross workspaces or self-approved.

SCIM provisioning writes use the same control plane. The human requester must
set `executor_id: "scim-service"` when requesting approval for a
`/api/v1/scim/v2/...` mutation. The SCIM bearer token cannot request or approve
its own changes; it can only execute the exact approved request once. In strict
mTLS mode, the SCIM client must also present an enrolled device certificate,
and the middleware creates a short-lived device-bound service session for that
request.

List approvals with `GET /api/v1/security/approvals`. Approval records
contain the request digest and a bounded redacted JSON preview; credential-like
fields (passwords, tokens, API keys, private keys, OTP/recovery values and
authorization headers) are replaced with `[REDACTED]`. The full request body
and submitted secrets are not persisted. Approval attempts and decisions are
written to the existing audit log. The
approver must use a distinct administrator account enrolled in MFA; configure
`MFA_ENCRYPTION_KEY` and enroll MFA before relying on this workflow. This is
an application-level two-person approval control, not a substitute for
phishing-resistant MFA, an independently secured management plane or external
immutable audit storage.

Login/bootstrap and other explicitly public authentication endpoints remain
available for the initial authentication flow. Protected API calls require a normal user session and an enrolled device
certificate; SCIM service calls are the exception and require a separate
enrolled device identity plus a human-approved executor grant in strict mode. Master API tokens,
development identities, and SCIM service tokens are not accepted as substitutes
for a device-bound user session while this enforcement mode is enabled.

This application-side integration does not itself configure TLS termination,
certificate authorities, gateway header stripping, proxy secrets, host firewall
rules, or VLAN/network segmentation. Those must be deployed and independently
verified. The base Compose deployment now places the API and worker on an
application-ingress network, while Redis and PostgreSQL are reachable only on
an internal protected-data network; the simulation gateway joins only the
application-ingress network. The API/worker bridge is intentional because they
need service-to-service access. This is container-level segmentation, not a
replacement for host firewalls, VLANs, cloud security groups, a separately
isolated management plane, or an independent backup network. Docker host
administrators remain inside the host trust boundary.
Device enrollment/revocation remains an administrator-only operation and is
provided as a local Main Server CLI rather than a remotely callable endpoint.
Install the project, then run these commands from a trusted administrator
session on the Main Server:

```bash
nexora-zero-trust enroll --device-id workstation-01 --tenant-id default --certificate /secure/path/workstation-01.pem --ca-certificate /secure/path/device-ca.pem
nexora-zero-trust list --tenant-id default
nexora-zero-trust revoke --device-id workstation-01
```

The CLI validates the device leaf certificate against the supplied CA
certificate (issuer, CA constraints, current validity, digital-signature key
usage, clientAuth EKU and signature) before hashing its DER encoding with
SHA-256. It records attempt, success, inventory-read and revocation events in
the existing NEXORA audit log. Enroll only certificates issued by the same
device CA configured at the mTLS gateway. Protect the policy database and its
directory with OS-level permissions and backups. The policy and approval
stores use the shared SQLCipher-aware connection factory, so
`DATABASE_ENCRYPTION_KEY` also encrypts this security state when configured.
On POSIX systems the stores enforce mode `0600` for the database and `0700`
for its parent directory; on Windows, apply equivalent NTFS ACLs to the data
directory. Never expose the CLI or its database to client computers.

A concrete Caddy + Uvicorn mutual-TLS deployment is included in
`docker-compose.mtls.yml`, `deploy/mtls-gateway/Caddyfile`, and
`deploy/mtls-gateway/README.md`. It terminates verified client certificates
at Caddy, forwards only Caddy's computed SHA-256 fingerprint, and uses a
separate client certificate for TLS from Caddy to Uvicorn. Bootstrap the
private deployment PKI with `scripts/bootstrap-mtls-pki.sh` and issue
individual device certificates with `scripts/issue-device-certificate.sh`.
Run the overlay only after reviewing the certificate, domain, firewall and
Docker subnet configuration in its deployment guide.

Host firewall and VLAN segmentation steps are documented in
`deploy/firewall/README.md`. A network-isolated management plane, CA key
ceremony, certificate renewal/revocation operations, and external immutable
audit storage remain deployment requirements.

## Production deployment gates

- Do not use development-mode authentication on a network-accessible server.
- Do not expose a shared master API token to ordinary client devices.
- Prefer per-user, per-device short-lived credentials and phishing-resistant
  administrator MFA.
- Bind public listeners only to the intended gateway interface.
- Keep database, Redis, metrics, SSH/RDP and orchestrator management ports
  private; allow only explicit service-to-service flows.
- Run services as dedicated non-root identities with read-only root filesystems,
  dropped Linux capabilities, no-new-privileges, resource limits and syscall
  confinement where supported.
- Store audit events remotely or in append-only/WORM storage outside the
  application host's administrative trust boundary.
- Use immutable/offline backups with separately held credentials and routinely
  test restoration.

## Qualification

Unit tests for the policy primitives are in `tests/test_zero_trust.py`.
They do not constitute a network penetration test, production mTLS test,
host-hardening assessment, backup restore test, or multi-host lateral-movement
exercise. Those require an isolated deployment environment and explicit
infrastructure-specific qualification.
