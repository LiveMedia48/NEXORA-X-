# NEXORA-X Security Policy

## Reporting a vulnerability

Do not publish passwords, API keys, access tokens, private data or a working exploit in a public issue.

If GitHub private vulnerability reporting is enabled for this repository, use the repository's Security → Advisories → Report a vulnerability flow. Otherwise, contact the maintainer through the GitHub profile and request a private disclosure channel.

Include an impact description, affected commit/version and deployment mode, safe reproduction steps, and a suggested mitigation if known. Allow time for coordinated investigation and remediation before public disclosure.

## Secure deployment baseline

- Set `APP_ENV=production`, configure a unique high-entropy `API_ACCESS_TOKEN`, and keep all secrets in a secret manager. Rotate exposed credentials immediately.
- Use HTTPS for every non-local deployment. Do not expose unauthenticated development mode to an untrusted network.
- Use the shortest practical session lifetime. Revoke sessions after password reset, account disable, role changes, and suspected compromise.
- Use workspace-scoped authorization on every read and write. A workspace identifier supplied by a client is a selector, never proof of membership.
- Require MFA for privileged accounts where operationally possible. Protect the MFA encryption key and recovery codes separately from the database.
- Configure OIDC with a trusted issuer, HTTPS redirect URI, exact redirect allow-list, validated issuer/audience/nonce/state, and verified email claims. Never link identities based only on an unverified email.
- Configure SAML with strict validation, signed assertions, trusted IdP certificates, replay protection, and exact ACS/entity identifiers. Keep the optional SAML dependency installed only where required.
- Scope SCIM bearer tokens to one workspace, rotate them, and restrict role mapping to an explicit allow-list. SCIM must not silently grant administrator privileges.
- Prefer Vault or another managed secret store. Never log secret values, authorization headers, cookies, recovery codes, or raw session tokens.
- Parameterize SQL values. Allow-list dynamic SQL identifiers. Do not pass untrusted strings to shell commands; use argument vectors with `shell=False`.
- Treat user-controlled URLs as SSRF boundaries. Enforce HTTPS and destination allow-lists; block loopback, private, link-local and metadata destinations after DNS resolution as well as before connection. Disable redirects or revalidate every redirect target.
- Resolve user-controlled filesystem paths against a fixed root and reject traversal and symlink escapes.
- Run extensions only with signed manifests, pinned sandbox images, least-privilege capabilities, disabled network, read-only filesystems, resource limits, and explicit host-broker authorization.
- Use structured audit events with credential redaction. Keep logs access-controlled and retention-limited.
- Use shared-store rate limiting in multi-worker deployments; process-local limits do not protect horizontally scaled services.

## Security testing

CI runs static analysis, dependency auditing, and CodeQL. Add regression tests for every confirmed vulnerability and preserve a safe reproducer that does not use production data or credentials. Static scanners are heuristic and do not replace a manual threat model, deployment review, or authorized penetration test.

## Known limitations and operator responsibilities

- Security helpers are defense-in-depth primitives. They do not automatically secure call sites that do not use them.
- URL validation of DNS names alone cannot prevent DNS rebinding; enforce resolved-address checks at connection time or use a controlled egress proxy.
- In-memory rate limiting is process-local. Use Redis or another shared atomic backend for multi-process deployments.
- MFA enforcement, session policy, SSO trust configuration, SMTP recovery, Vault access policy, and workspace isolation must be verified against the actual deployment configuration.
- Simulators and hardware adapters are not safety-certified physical control systems.
