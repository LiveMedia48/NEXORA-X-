# NEXORA-X production operations

This guide describes the production Compose overlay and operational controls. It is not a production certification; validate the target host, DNS, certificates, provider contracts and recovery objectives before go-live.

## Production stack

Requirements: Docker Engine with Compose v2, a patched Linux host (recommended), public DNS for the service and inbound TCP 80/443.

1. Create a local \`secrets/\` directory and restrict host ACLs.
2. Create independent \`api_access_token\` and (when OIDC is enabled) \`session_secret\` values of at least 32 characters. Configure MFA and database encryption keys only when those features are enabled. Add only credentials for integrations actually used.
3. Set \`NEXORA_DOMAIN\`, \`ACME_EMAIL\`, and \`APP_PUBLIC_URL=https://your-domain.example\`.
4. Validate with \`.\scripts\validate-production.ps1\`, or run Docker Compose config validation and \`python -m nexora.deployment.validation\` on Linux.
5. Start with \`docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --build\`.
6. Check \`docker compose -f docker-compose.yml -f docker-compose.production.yml ps\` and run \`.\scripts\smoke-test.ps1 -BaseUrl https://your-domain.example\`.

The overlay starts API, worker, Redis and Caddy. API and worker share the named SQLite data volume and must remain on one Docker host. Do not scale SQLite-backed API/worker across hosts. The optional PostgreSQL queue profile does not convert all application persistence to PostgreSQL.

## Image and container security

The application image runs as UID/GID 10001. Application containers drop Linux capabilities, enable \`no-new-privileges\`, use a read-only root filesystem and bounded temporary storage, and apply PID/CPU/memory limits. Do not mount the Docker socket, host root or broad host directories. For regulated/high-assurance environments, pin image digests and dependencies through reviewed changes. Scan images with Trivy or an equivalent tool and retain SBOM/scan artifacts; a clean scan is not a certification.

Compose interpolation is not a secret manager. Prefer mounted secret files or Vault. Never commit \`.env\`, \`secrets/\`, tokens, certificates or private keys. Protect Caddy ACME state and keep recovery keys separately.

## TLS reverse proxy

Caddy terminates TLS, obtains certificates automatically and forwards internally to \`nexora:8000\`. Point DNS to the host, set \`NEXORA_DOMAIN\` and \`ACME_EMAIL\`, and permit inbound 80/443. Caddy probes \`/ready\` and adds HSTS/security headers. If using an external load balancer, firewall the API port to the proxy network, set \`TRUSTED_PROXY_IPS\` to exact proxy CIDRs and ensure the proxy overwrites forwarded headers. Never trust arbitrary client-supplied \`X-Forwarded-For\`.

## Lifecycle, logs and monitoring

\`/health\` is liveness; \`/ready\` checks persistent database and configured queue health and is the routing gate. The worker is a separate process with graceful stop periods. Inspect queue backlog, expired leases and failed tasks during releases. Compose JSON logs rotate locally; forward them to a protected central log service. Do not log prompts, credentials, authorization headers or request bodies.

Prometheus examples are in \`deploy/prometheus.yml\` and \`deploy/alerts.yml\`. Protect the bearer-token file and metrics endpoint. HTTP metrics are process-local and reset on restart; they are not durable multi-replica aggregation. The OTLP Collector example is in \`deploy/otel-collector.yml\`; configure an HTTPS collector endpoint and secret OTLP headers. The example uses debug export only and must be replaced with a secured durable backend for production.

## Backup, restore and disaster recovery

Set explicit RPO/RTO with the service owner; this repository does not prescribe universal values. For SQLite, stop API and worker writes for a consistent backup window. Use \`.\scripts\backup.ps1\` on Windows, or a trusted host backup tool/one-shot helper to snapshot the named \`nexora_data\` volume. Never assume copying a live SQLite database file is safe while WAL writes are active. Encrypt archives and transfer them off-host; verify checksums and access controls.

Preserve \`DATABASE_ENCRYPTION_KEY\`, \`MFA_ENCRYPTION_KEY\`, backup passphrase, session continuity settings and external integration credentials in a separate secret manager. Losing encryption keys can make data unrecoverable. Restore only after stopping API and worker. Verify backup checksums, run restore/integrity/schema checks, start services, then verify readiness, authentication, dashboard, queue, provider connectivity and alert delivery. Perform scheduled isolated restore drills; a backup is not proven until a restore and application-level checks succeed.

For disaster recovery: isolate the failed host and preserve evidence; provision a clean patched host; restore off-host data and secrets; verify integrity before starting writers; run smoke tests; then repoint DNS. Record actual recovery time and data-loss window.

## Windows scripts

- \`setup.ps1\`: creates the Python virtual environment and installs development dependencies.
- \`run.ps1\`: starts the local API on loopback.
- \`test.ps1\`: executes pytest.
- \`validate-production.ps1\`: validates merged Compose configuration and production environment.
- \`smoke-test.ps1\`: checks liveness, readiness and unauthenticated API rejection.
- \`backup.ps1\` / \`restore.ps1\`: verified backup and restore tooling. Stop all writers before restore.

## Production acceptance checklist

- [ ] Host, Docker daemon, firewall, DNS and certificate renewal verified.
- [ ] Production secrets supplied out-of-band and recovery keys escrowed.
- [ ] Compose and environment validation pass.
- [ ] Image scan and SBOM reviewed.
- [ ] API and worker start with resource limits and readiness checks.
- [ ] Public TLS smoke tests pass.
- [ ] Prometheus scraping and alert delivery tested.
- [ ] OTLP telemetry verified in the selected backend.
- [ ] Off-host backup and isolated restore drill completed.
- [ ] Incident contacts, RPO/RTO, rollback image and DNS rollback documented.

Do not mark deployment production-ready solely because containers start or health endpoints return 200.
