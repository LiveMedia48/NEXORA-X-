# Security policy

## Reporting a vulnerability

Do not publish passwords, API keys, access tokens, private data or a working exploit in a public issue.

If GitHub private vulnerability reporting is enabled for this repository, use the repository's Security → Advisories → Report a vulnerability flow. Otherwise, contact the maintainer through the GitHub profile and request a private disclosure channel.

Include:
- A concise impact description.
- Affected commit, version and deployment mode.
- Reproduction steps that do not expose real credentials or other users' data.
- Suggested mitigation, if known.

Please allow time for investigation and a coordinated fix before public disclosure.

## Security boundaries

- Never commit .env, credentials, private datasets, backup passphrases or production database files.
- Development mode without API_ACCESS_TOKEN is intended for localhost only.
- The current bearer token is a shared operator credential, not multi-user authentication.
- Encrypted backup archives are supported when BACKUP_ENCRYPTION_PASSPHRASE is set; this does not encrypt live SQLite files. The static source audit is heuristic and does not replace expert review or penetration testing.
- Simulators must never be treated as safety-certified physical control systems.
## Authentication and account security

- Configure `APP_ENV=production` and a unique `API_ACCESS_TOKEN` before public deployment. The master token is an administrative service credential; keep it in a secret manager and rotate it if exposed.
- Bootstrap the first administrator once through `POST /api/v1/auth/bootstrap`. In production, include the configured master bearer token in the Authorization header. The endpoint refuses all subsequent bootstrap attempts after an account exists.
- User passwords are PBKDF2-HMAC-SHA256 hashed with per-user random salts. Bearer session tokens are random and only their SHA-256 hashes are stored.
- Set `SESSION_TTL_HOURS` to the shortest practical lifetime. Users should log out when finished; administrators should disable compromised accounts to revoke all their active sessions.
- Use HTTPS for all non-local deployments. Do not expose development mode without authentication to a public network.
- Roles are workspace-scoped (admin/operator/viewer); each workspace's application records are stored in a separate SQLite database. User provisioning, role changes, account disable and last-active-admin safeguards are restricted to the authenticated workspace.
- Workspace databases are created under the `DATABASE_PATH` sibling directory named `<database-stem>_workspaces`. Back up and restore with the full-workspace PowerShell scripts; copying only the central database omits tenant application records.
- SAML SSO is not implemented. SCIM group-to-role mapping is supported through an explicit server-side allow-list. SCIM 2.0 Users and Groups provisioning is optional and requires a separate high-entropy `SCIM_TOKEN` scoped to one configured workspace. Group membership changes roles only when the operator explicitly configures the `SCIM_ROLE_MAPPING` JSON allow-list; admin elevation is opt-in and last-active-admin protection is enforced. Optional OpenID Connect SSO is available when configured with an HTTPS issuer/redirect URI and a strong `SESSION_SECRET`; only verified-email identities can be linked, and new users receive viewer role. Optional email verification can be enforced for newly created accounts with `REQUIRE_EMAIL_VERIFICATION=true`; SMTP delivery must be configured before enabling the policy. Verification tokens are hashed, single-use and expire after 30 minutes. Email password recovery also requires SMTP; reset tokens are hashed, expire after 15 minutes, are single-use and revoke active sessions after a successful reset. TOTP MFA is supported when `MFA_ENCRYPTION_KEY` is configured.
- MFA secrets are encrypted with Fernet and recovery codes are stored as hashes. Preserve and back up `MFA_ENCRYPTION_KEY`; rotating or losing it without a controlled re-enrollment plan makes existing TOTP secrets unreadable. Recovery codes are displayed only once and each code is single-use.
- Enabling MFA does not make the master `API_ACCESS_TOKEN` require a second factor. Treat that service credential as a separate high-privilege secret and store it in a secret manager.
