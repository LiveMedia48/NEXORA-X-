# NEXORA-X operations runbook

This runbook covers routine operation of the repository's implemented software services. Keep production secrets outside Git and outside dashboard source code.

## 1. Windows development

From the repository root in PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
.\scripts\test.ps1
.\scripts\run.ps1
```

Open `http://127.0.0.1:8000/dashboard`. Development mode is localhost-only. Do not expose it to a public network.

## 2. Production secrets

Generate independent random values; do not reuse passwords or commit the resulting values:

```powershell
$env:API_ACCESS_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:SESSION_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:MFA_ENCRYPTION_KEY = (python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
```

Persist the values in the deployment secret manager before restart or redeployment. Losing `SESSION_SECRET` invalidates signed OIDC state/session cookies. Losing the same `MFA_ENCRYPTION_KEY` prevents decryption of enrolled TOTP secrets. Back up the MFA key separately from database backups.

For Docker Compose, provide secrets through host environment variables or the read-only `secrets\` directory described in `docs/DEPLOYMENT.md`:

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail 200 nexora
```

The Compose API port is bound to localhost. Configure TLS and a trusted reverse proxy before public access. Only put the actual proxy addresses/CIDRs in `TRUSTED_PROXY_IPS`; do not trust arbitrary forwarded headers.

## 3. First administrator and accounts

Use the one-time bootstrap route to create the first administrator. In production, send the master bearer token in the Authorization header. Bootstrap closes after the first administrator is created. Create individual accounts for operators; do not share the master token for routine user access. Assign the least-privileged role required.

The optional OIDC, SCIM, email verification, password recovery and TOTP MFA functions require their respective identity-provider, SMTP and encryption-key configuration. Verify each integration against a non-production tenant before enabling it for users.

## 4. AI providers

The local echo provider is a connectivity demo, not a language model. Ollama requires a separately installed local server and model. OpenAI, Anthropic and Gemini require operator-owned API credentials supplied through server environment secrets. Never place provider keys in browser code, request payloads, screenshots or Git history.

Use the provider registry to inspect configuration state. A configured key does not prove network reachability; execute a controlled test request. Review provider billing, retention and data-processing terms before sending sensitive content.

## 5. Agent queue and schedules

Run a worker from the repository environment:

```powershell
nexora-worker --poll-interval 1 --lease-seconds 300 --concurrency 2
```

For a bounded one-pass run:

```powershell
nexora-worker --once --concurrency 2
```

Workers process workspaces sequentially and can use multiple consumers. SQLite queue sharing is supported only by same-host processes using a local persistent volume. Do not put the SQLite database on a network filesystem or use it as a multi-host queue. For multi-host deployments, design and validate a server-database/queue backend before scaling out.

Review queued, running, failed and completed task records. Retry only after checking the original task's side effects; retries can repeat external side effects if an operator-added tool is not idempotent. The built-in tools are bounded local calculators/simulators.

## 6. Backups and restore

For the full-workspace backup scripts, stop writes during backup/restore maintenance windows where required by the deployment procedure. Protect backup files and keep recovery secrets separately.

Optional encrypted archive:

```powershell
$env:BACKUP_ENCRYPTION_PASSPHRASE = (python -c "import secrets; print(secrets.token_urlsafe(40))")
.\scripts\backup.ps1
```

Restore only after stopping the API and worker processes:

```powershell
.\scripts\restore.ps1 -BackupPath "backups\<backup-folder>"
```

For encrypted archives, set the same `BACKUP_ENCRYPTION_PASSPHRASE` before restore. Verify the restored database and start the service only after the restore script reports success. Keep at least one tested backup outside the host.

## 7. Health and incident checks

- `GET /health`: process liveness.
- `GET /ready`: database integrity/readiness; expect HTTP 503 if checks fail.
- `GET /api/v1/metrics`: authenticated Prometheus metrics; process-local and reset at restart.
- Check application and worker logs for task failures, expired leases, SMTP/OIDC errors and Redis connection failures.
- If Redis is configured and unavailable, API rate limiting fails closed with HTTP 503. Restore Redis connectivity rather than disabling the limiter blindly.
- On suspected credential exposure, rotate the affected secret, revoke user sessions where appropriate, inspect audit events and review repository history.

## 8. Release verification

Before each release:

1. Run `pytest -q` on Python 3.11, 3.12 and 3.13.
2. Run the Redis integration test against a real Redis service.
3. Validate Docker Compose configuration and build the production image.
4. Verify production authentication rejects unauthenticated API requests.
5. Run Windows setup, tests and backup checks.
6. Run Bandit, pip-audit and CodeQL; review all findings rather than treating a green scanner as a certification.
7. Test backup restoration in an isolated environment.
8. Verify the actual IdP, SMTP, AI provider and reverse-proxy configuration used by the target deployment.

## 9. Capability and safety boundary

The included robotics, quantum, EEG/BCI, IoT, spatial/XR, biotechnology, materials, photonics and orbital components are local research calculations or simulators as documented. They do not operate physical devices, diagnose medical conditions, perform certified engineering, or provide mission-grade control. Production connections require authorized vendor SDKs, hardware, credentials, safety interlocks and domain validation. Multi-host worker coordination, centralized secrets, live database encryption-at-rest, external SIEM/EDR, and independent security certification are not supplied by this repository.


## Bounded HTTP load test

Install the project, then run a read-only GET test against an endpoint you own:

```powershell
$env:API_ACCESS_TOKEN = "[your operator token]"
nexora-load-test --url http://127.0.0.1:8000/health --requests 1000 --concurrency 20 --timeout 5
```

The default target is the unauthenticated liveness endpoint. For authenticated routes, the tool reads the bearer token from the environment variable named by `--token-env` (default: `API_ACCESS_TOKEN`). It only issues GET requests and limits runs to 100,000 requests, 128 concurrent workers and a 60-second per-request timeout. Treat results as an initial load signal, not a capacity certification; run against a staging deployment and monitor server, database and Redis resources.


## Production release and recovery controls

Use the hardened production overlay documented in [PRODUCTION_OPERATIONS.md](PRODUCTION_OPERATIONS.md). Before release, run `.scriptsalidate-production.ps1`, deploy with `docker compose -f docker-compose.yml -f docker-compose.production.yml --profile workers up -d --build`, then run `.scriptssmoke-test.ps1 -BaseUrl https://your-domain.example`. Keep API and worker on the same host while SQLite is the application database. Stop both writers before restore; test off-host backup recovery in an isolated environment and record actual RPO/RTO. Do not treat a green CI run as proof of a live production deployment.
