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
