# NEXORA-X deployment guide

## Windows local development

1. Install Python 3.11 or newer.
2. Clone the repository.
3. Run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
.\scripts\run.ps1
```

4. Open `http://127.0.0.1:8000/dashboard`.
5. Run `.\scripts\test.ps1` to execute the test suite.

Development mode defaults to localhost and does not require an API token. Do not expose this mode to a public network.

## Docker production mode

Requirements: Docker Engine and Docker Compose plugin.

Generate a strong token and start:

```powershell
$env:API_ACCESS_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose up -d --build
```

Alternatively, create `secrets/api_access_token` and do not set `API_ACCESS_TOKEN` in the shell. The application validates the token at startup, so production still fails closed if neither source is present.

The Compose configuration:
- Starts a private Redis 7 service for atomic shared API rate limiting. Redis is not published to the host; the API connects over the Compose network. The limiter fails closed with HTTP 503 if Redis is unavailable. For a custom Redis endpoint set `REDIS_URL`.
- Sets `APP_ENV=production`; startup requires `API_ACCESS_TOKEN`, supplied either as a host environment variable or `secrets/api_access_token`.
- Binds the service to `127.0.0.1:8000`, not all network interfaces.
- Runs the container as an unprivileged user.
- Uses a persistent named volume for SQLite data.
- Makes the container root filesystem read-only and gives `/tmp` a small no-exec temporary filesystem.
- Enables a health check and `no-new-privileges`.

Open the dashboard and paste the token into the token field. The token is held only in the current page's memory and is not written to browser storage.

To stop:

```powershell
docker compose down
```

To stop without deleting the persistent database volume, do not add `-v`. Back up the named volume before upgrades or migration work.

### File-based Docker secrets

For deployments where credentials should not be passed as environment variables, create a local `secrets\` directory beside `docker-compose.yml` and put one secret per file. Pydantic loads files from `/run/secrets`; filenames are the lowercase setting names (for example `api_access_token`, `openai_api_key`, `mfa_encryption_key`, `smtp_password`, `oidc_client_secret`, `scim_token`, and `reference_gateway_token`). The Compose service mounts this directory read-only. Keep the directory out of Git (it is ignored), restrict host permissions so only the deployment account and container UID/GID 10001 can read the required files, and back up recovery keys separately. The container mount is read-only; this does not replace host ACLs or a centralized secret manager. Environment variables retain higher priority if the same setting is also supplied there. For local development, set `NEXORA_SECRETS_DIR` only if you add a custom settings source; the default file location applies inside the Compose container.

Example PowerShell setup:

```powershell
New-Item -ItemType Directory -Force secrets | Out-Null
python -c "import secrets,pathlib; pathlib.Path('secrets/api_access_token').write_text(secrets.token_urlsafe(48))"
# Ensure API_ACCESS_TOKEN is not set in the shell; the mounted file supplies it.
docker compose up -d --build
```

## SQLite backup and integrity check

From the repository root on Windows, run:

```powershell
.\scripts\backup.ps1
```

This creates a timestamped copy under `backups\`, refuses to overwrite an existing backup and verifies the SQLite integrity check before reporting success. Keep backups on separate protected storage. Restore only while the NEXORA-X server is stopped. The restore script verifies the backup, checks schema compatibility, writes a temporary database, verifies the copy and atomically replaces the destination. It requires an explicit confirmation word. Example:

```powershell
.\scripts\restore.ps1 -BackupPath "backups\nexora_20261223_120000"
```

For a custom database path, pass `-DatabasePath` too. For a custom backup path:

```powershell
.\scripts\backup.ps1 -DatabasePath "D:\NEXORA\nexora.db" -BackupDirectory "E:\NEXORA-Backups"
```


## Encrypted full-workspace backups

For encrypted backups, set a long unique passphrase in the PowerShell session before running the existing backup script:

```powershell
$env:BACKUP_ENCRYPTION_PASSPHRASE = (python -c "import secrets; print(secrets.token_urlsafe(40))")
.\\scripts\\backup.ps1
```

The script creates a `.nxbak` file encrypted with AES-256-GCM and a PBKDF2-HMAC-SHA256-derived key. Keep the passphrase in a separate secret manager or offline recovery record; losing it makes the archive unrecoverable. Set the same environment variable before `restore.ps1`. Without the variable, backups remain unencrypted for backward compatibility. This protects backup files, not the live SQLite volume; use BitLocker, LUKS or encrypted cloud volumes for database-at-rest protection.

## Observability and metrics

Use `GET /health` for liveness and `GET /ready` for database-backed readiness. The readiness endpoint runs SQLite quick-check and foreign-key validation and returns HTTP 503 if the database is unhealthy. Configure container orchestration or reverse proxies to use `/ready` for traffic readiness and `/health` for process liveness.

NEXORA-X exposes Prometheus text-format request counters and latency histograms at `GET /api/v1/metrics`. The endpoint is covered by the same bearer-token authentication and rate limit as other API routes. Configure your Prometheus scraper with an `Authorization: Bearer <API_ACCESS_TOKEN>` header and protect that secret as a deployment credential. Metrics are held in process memory and reset on restart; when running multiple workers or replicas, scrape each process or use an external aggregation layer. API rate limits can be shared across replicas with the optional Redis backend; task queue coordination still uses same-host SQLite and is not multi-host safe. Avoid publishing this endpoint to unauthenticated networks.

## Full 14-domain local gateway simulation stack

The optional Compose overlay starts NEXORA-X and a private authenticated reference gateway, then configures all 14 provider bridge routes to use it. This gives an end-to-end API-to-gateway protocol path without external hardware:

```powershell
$env:API_ACCESS_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:NEXORA_REFERENCE_GATEWAY_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose -f docker-compose.yml -f docker-compose.simulation.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.simulation.yml ps
```

The gateway is private to the Compose network and is not published on a host port. The overlay adds only the exact hostname `nexora-reference-gateway` to `NEXORA_BRIDGE_HTTP_ALLOWLIST`; all other non-loopback gateway destinations continue to require HTTPS. Do not add public or untrusted hosts to this allow-list. Its responses explicitly identify simulation mode and `executed=false`. This validates the application-to-gateway protocol, not real hardware operations. Stop the stack with:

```powershell
docker compose -f docker-compose.yml -f docker-compose.simulation.yml down
```

## Local reference gateway simulator

For end-to-end gateway protocol testing without vendor equipment, start a separate local process:

```powershell
$env:NEXORA_REFERENCE_GATEWAY_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
nexora-reference-gateway
```

Configure the API process with `NEXORA_BRIDGE_ROBOTICS_URL=http://127.0.0.1:9000` and the same `NEXORA_BRIDGE_ROBOTICS_TOKEN`, then restart the API. Configure other provider URL/token pairs to the same local endpoint to exercise their respective allow-lists. The reference gateway authenticates every request and returns `hardware_connected=false` and `executed=false`; it does not simulate successful physical actuation and must never be treated as a safety or hardware validation.

## SCIM identity provisioning

Set `SCIM_TOKEN` to a separate random secret of at least 32 characters and `SCIM_WORKSPACE_ID` to an existing workspace. The API validates that workspace during startup. Register `https://your-host.example/api/v1/scim/v2` as the SCIM base URL at the identity provider and use the dedicated token as its bearer credential. Expose SCIM only through HTTPS; do not reuse `API_ACCESS_TOKEN` or a user session token. Provisioned users are assigned the `viewer` role. SCIM Groups and memberships are synchronized. To enable role mapping, set `SCIM_ROLE_MAPPING` to a JSON object mapping stable SCIM group externalIds to `viewer`, `operator` or `admin`, for example `{"group-operators":"operator","group-admins":"admin"}`. This server-side allow-list is opt-in; admin elevation is never accepted from arbitrary IdP claims, and the last active workspace administrator cannot be demoted.

## Reverse proxy and public hosting

The Compose file intentionally binds to loopback. If publishing behind a reverse proxy:
- Terminate TLS at the proxy and enable HTTPS.
- Keep the upstream private on the host/container network.
- Add request-size limits, edge rate limiting, monitoring and access logs at the proxy. The application rate limiter uses Redis in Compose; set `REDIS_URL` for a shared backend outside Compose.
- Store `API_ACCESS_TOKEN` in the deployment platform's secret manager.
- Restrict dashboard and API access to intended operators.
- Set TRUSTED_PROXY_IPS to a JSON list of exact proxy IPs/CIDRs (for example ["10.0.0.10","10.0.1.0/24"]). Only those peers may supply X-Forwarded-For. Leave it empty for direct connections; never trust forwarded headers from arbitrary peers.
- Production mode disables /docs, /redoc and /openapi.json. The dashboard loads JavaScript from a separate same-origin asset under a restrictive Content-Security-Policy.
- Back up and protect the SQLite volume.
- Perform a threat model and independent security review before production use.

NEXORA-X supports workspace-scoped accounts and roles. The optional master token remains a high-privilege service credential; do not share it among untrusted users. Workspace data is stored in separate SQLite files under the database path's sibling `_workspaces` directory. Back up and restore with the full-workspace scripts rather than copying only the central database. SQLite restore attempts BEGIN EXCLUSIVE and aborts when a writer holds the database; restore must still be performed with the application stopped because an idle process may not hold a SQLite write lock.


## Optional distributed PostgreSQL task queue

The default deployment uses workspace-isolated SQLite and is intended for one host. For cross-process/cross-host task delivery, create two local secret files (never commit them): `secrets/postgres_password` containing a long random password, and `secrets/postgres_queue_url` containing `postgresql://nexora:URL_ENCODED_PASSWORD@postgres:5432/nexora`. URL-encode special characters in the password.

Start PostgreSQL and the API:

```powershell
docker compose --profile distributed up -d --build
```

Start two queue workers:

```powershell
docker compose --profile distributed --profile workers up -d --scale nexora-worker=2
```

The API and worker load POSTGRES_QUEUE_URL from the read-only `/run/secrets/postgres_queue_url` file. PostgreSQL uses a persistent `postgres_queue_data` volume and is not published to the host network. Restrict host file permissions and back up the PostgreSQL volume using PostgreSQL-aware backup procedures.

**Storage boundary:** PostgreSQL centralizes queue delivery and task state only. User identities, workspace registries, schedules, research data, digital twins, audit records and other tenant application records remain in SQLite. This is not a complete multi-host application-storage migration; do not run multiple API replicas against independent local SQLite volumes and assume tenant data or identity is shared. The default SQLite mode remains available when POSTGRES_QUEUE_URL is unset.


## Optional physical hardware transports

Install the protocol packages on the host/worker that has the required network or serial access:

```powershell
python -m pip install -e ".[hardware]"
```

Configure `NEXORA_HARDWARE_DEVICES` as a JSON array in the server environment. Example for an operator-owned Modbus TCP endpoint:

```json
[{"id":"plc-1","domain":"iot","driver":"modbus-tcp","endpoint":"192.0.2.10","port":502,"unit_id":1,"enabled":true}]
```

Supported drivers: `modbus-tcp`, `scpi-tcp`, `mqtt`, `opcua`, `serial-json`, `http-json`, `ble-gatt`, `can-bus`, and separately installed `plugin` drivers. The canonical domain identifiers include `edge-iot` (not `iot`). Do not expose device networks directly to public clients. Restrict network egress, use VPN/private network segmentation, and set exact node/topic/register/characteristic/CAN-ID allow-lists. Device write calls require `allow_writes=true` in the device configuration and an authenticated administrator's explicit `approved=true` request; operators cannot self-approve physical writes. Read/write semantics and safe limits must be confirmed against the manufacturer's documentation before use. No device discovery or connection occurs until the operator invokes a health or operation endpoint. BLE and CAN additionally require the host Bluetooth adapter/BlueZ access or a configured CAN interface/vendor adapter.


## Optional SAML 2.0 single sign-on

Install the SAML extra (`python -m pip install -e ".[saml]"`), configure the IdP entity ID, HTTPS SSO URL and X.509 signing certificate, then set the SP entity ID and exact ACS URL. Set `SESSION_SECRET` to a persistent random value of at least 32 characters. Publish `GET /api/v1/auth/saml/metadata` to the IdP and register `POST /api/v1/auth/saml/acs` as the assertion consumer endpoint. The login entry point is `GET /api/v1/auth/saml/login`.

The SP requires signed SAML responses and assertions, rejects unsolicited responses, binds the ACS response to the initiating request ID and requires a verified-email attribute unless the operator explicitly sets `SAML_TRUST_IDP_EMAIL_VERIFICATION=true`. The IdP certificate must be rotated deliberately with the identity-provider configuration. Production requires HTTPS. SAML MFA is honored only when the configured `SAML_MFA_ATTRIBUTE` contains a truthy value. SAML account provisioning uses the configured default workspace and viewer role; local MFA enforcement remains active.


## Optional live database encryption with SQLCipher

The container image installs the SQLCipher runtime. Set `DATABASE_ENCRYPTION_KEY` to a random secret of at least 32 characters and provide the same key to every API and worker process (prefer a mounted secret file named `database_encryption_key`). Losing or changing this key makes the encrypted databases unreadable.

For an existing plaintext installation, stop every API and worker first, take and verify a separate backup, then run the one-time migration command in an environment with SQLCipher installed and the key set:

```powershell
python -m pip install -e ".[sqlcipher]"
$env:DATABASE_ENCRYPTION_KEY = "replace-with-a-long-random-secret"
nexora-db-encrypt --database-path "data/nexora.db"
```

The migration converts the central identity database and each existing workspace database in place using a verified temporary encrypted copy. Do not run it while the application is active. The same key must be used by backup/restore utilities. SQLCipher is optional; without the key, the application continues to use standard SQLite. Backups should still be stored on encrypted, access-controlled storage.


## Optional centralized observability with OpenTelemetry

The application retains its low-overhead Prometheus `/api/v1/metrics` endpoint and can additionally export FastAPI request traces and periodic metrics over OTLP/HTTP. Install with `python -m pip install -e ".[observability]"` (the production container includes this extra). Set `OTEL_EXPORTER_OTLP_ENDPOINT` to the collector base URL, `OTEL_SERVICE_NAME` to the deployment identity, and optionally `OTEL_EXPORTER_OTLP_HEADERS` for collector authentication. The exporter sends to `/v1/traces` and `/v1/metrics`. Production requires HTTPS. Authentication headers are treated as secrets. Request bodies and authorization headers are not captured by this integration. If no endpoint is configured, the exporter remains disabled.


## Hardened production deployment (recommended)

For the TLS-terminated production stack, use the production overlay rather than the local-development command above. Set `APP_ENV=production`, `APP_PUBLIC_URL=https://your-domain.example`, `NEXORA_DOMAIN` and `ACME_EMAIL`; supply secrets through `secrets/` or an external secret manager. Then run:

```powershell
.\scripts\validate-production.ps1
docker compose -f docker-compose.yml -f docker-compose.production.yml --profile workers up -d --build
docker compose -f docker-compose.yml -f docker-compose.production.yml --profile workers ps
.\scripts\smoke-test.ps1 -BaseUrl https://your-domain.example
```

The overlay starts Caddy, API, worker and Redis. See [PRODUCTION_OPERATIONS.md](PRODUCTION_OPERATIONS.md) for TLS, monitoring, resource sizing, backup/restore and disaster recovery procedures. A real deployment is not validated until the public endpoint, alerts and an isolated restore drill have been tested.
