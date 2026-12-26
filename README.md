# NEXORA-X

**The Adaptive Future Technology Research & Development Ecosystem (2026–2051 and beyond)**

Created by **Mani Thrissur 48** · GitHub: [@LiveMedia48](https://github.com/LiveMedia48)

NEXORA-X is a modular platform for researching and integrating emerging technologies: AI, AGI research, autonomous agents, robotics, quantum computing, cybersecurity, biotechnology, spatial computing, digital twins, brain-computer interfaces, edge AI/IoT, advanced materials, future energy, space technology and advanced computing.

> **Version: 0.49.0.** The repository contains a runnable FastAPI backend, browser dashboard, SQLite persistence, durable agent task history, a permission-gated local tool runtime, optional bearer-token API protection, Ollama/OpenAI/Anthropic/Gemini and OpenAI-compatible AI adapters, digital-twin history, dependency-aware agent workflow DAGs with bounded parallel execution, research calculators across multiple technology domains, secure Docker deployment and automated CI tests.

## Current features

- Dashboard: `http://127.0.0.1:8000/dashboard`
- API docs: `http://127.0.0.1:8000/docs`
- SQLite persistence for research notes, digital-twin state/history, agent tasks, workflows and audit events, with verified backup and atomic restore utilities.
- Agent task listing and lookup across application restarts.
- Dependency-aware agent workflow DAGs (up to 10 steps), bounded parallel execution, persisted workflow history, cycle/dependency validation and per-tool approval enforcement.
- Agent tools for DNA analysis, EEG band-power, IoT telemetry, 3D transforms, circular orbit calculation, XRD d-spacing, LIF neurons and quantum statevector simulation and static source auditing; robot and energy simulations require approval.
- Allow-listed local agent tools; energy simulation requires explicit approval.
- **14 configurable external technology gateways** for robotics, quantum, BCI, XR, IoT, laboratory systems, space, SIEM/cybersecurity, biotechnology, materials, energy, digital twins and advanced computing. The dashboard can inspect and invoke configured gateways; remote endpoints require HTTPS and bearer tokens, while device-affecting operations require explicit operator approval. An authenticated local reference gateway is included for protocol testing; it is simulation-only and never controls hardware. See [gateway configuration](.env.example) and [implementation status](docs/IMPLEMENTATION_STATUS.md).
- **Cross-platform technology interoperability inventory and evidence-backed compatibility registry**: read-only Linux SMBIOS/DMI + PCIe/USB enumeration, Windows CIM system/board/CPU/BIOS metadata, macOS System Profiler metadata, and administrator-gated technology profile registration with explicit Verified/Partial/Experimental/Unsupported status. See [Technology Interoperability](docs/TECHNOLOGY_INTEROPERABILITY.md). Windows PCIe/USB and macOS IOKit collectors, durable multi-worker profile persistence and vendor-specific integrations remain explicit gaps.\n- **Physical hardware transport framework** for Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON, HTTPS JSON, Bluetooth LE GATT, classic CAN, plus the optional live AV protocols OSC UDP, Art-Net ArtDMX, sACN E1.31 and MIDI; reviewed vendor-driver plugins are also supported. Device inventory is non-connecting; health checks are explicit. Physical writes require device-side write enablement, a separate requester/reviewer two-person approval, one-time execution by the approving administrator and protocol-specific allow-lists. Exact device models, vendor payloads, host adapters and hardware-in-the-loop validation remain deployment-specific. See [hardware driver setup](docs/HARDWARE_DRIVERS.md).
- Multi-user identity with one-time administrator bootstrap, PBKDF2 password hashing, expiring/revocable bearer sessions, admin user provisioning, account disable and viewer/operator/admin role enforcement.
- Workspace isolation with a separate SQLite application database per tenant, workspace-scoped user administration and a worker that processes all tenants.
- Full-workspace backup/restore covering central identities and all existing tenant databases.
- Parallel durable queue workers (1–32 consumers per process) and an optional Docker Compose worker profile. An optional PostgreSQL SKIP LOCKED queue backend supports cross-process/cross-host task claims, lease fencing, retries and workspace-scoped task visibility; tenant application data and identity remain in workspace SQLite databases. API, Redis and worker containers have bounded CPU/memory/PID budgets; API and worker drop all Linux capabilities, use read-only root filesystems and run without privilege escalation; worker runs as UID/GID 10001.
- Optional TOTP MFA with encrypted secrets, single-use recovery codes and enforced second-factor login; dashboard setup and OTP login controls.
- Optional email password recovery with hashed one-time reset tokens, 15-minute expiry, per-account cooldown and session revocation after reset.
- Optional email verification policy for admin-created accounts and new workspace owners, with hashed single-use tokens and dashboard verification links.
- Optional OpenID Connect SSO with authorization-code flow, signed state sessions, verified-email linking, viewer provisioning and local-TOTP MFA-claim enforcement.
- Optional workspace-scoped SCIM 2.0 Users and Groups provisioning with discovery, membership management, dedicated service token, least-privilege viewer role, session revocation and opt-in group-to-role mapping.
- Optional master bearer token for operator recovery and service automation; user sessions can authenticate API requests when configured.
- Per-client API rate limit (default 120 requests per minute), configurable via `API_RATE_LIMIT_PER_MINUTE`; optional atomic Redis sliding-window backend shares limits across API replicas and fails closed if Redis becomes unavailable.
- Authenticated Prometheus request counters and latency histograms at `GET /api/v1/metrics` (process-local, bounded-memory).
- Defensive AST-based source audit detects selected unsafe code patterns without executing or retaining submitted source.
- Production mode refuses to start without an API access token.
- Docker deployments can load sensitive settings from read-only mounted secret files under `/run/secrets`, with environment-variable overrides and a Git-ignored local `secrets/` directory.
- Local echo demo plus Ollama, OpenAI Responses API, Anthropic Messages API and Google Gemini generateContent adapters; cloud provider keys remain server-side.
- AI provider registry, configurable fallback order, sanitized fallback outcomes and a bounded evaluation API with latency and response-quality checks.
- Model-driven function calling for OpenAI, Anthropic and Gemini, restricted to registered non-approval tools with a five-call ceiling, argument/output bounds and audit events.
- Tenant-scoped AI model registry with provider/model/version tracking, enable/disable controls, persistent evaluation history, versioned smoke benchmarks, evaluation-gated lifecycle stages and runtime quality/latency monitoring.
- Deterministic energy simulation, defensive configuration baseline, bounded robot simulator and a pure-Python quantum statevector simulator (up to 12 qubits).
- Research calculators for DNA sequence statistics, IoT telemetry validation, 3D spatial transforms, ideal circular orbits, offline EEG band-power analysis, leaky integrate-and-fire neurons, photonic Mach-Zehnder simulation and XRD d-spacing.
- Windows PowerShell setup/run/test scripts, non-root Docker image and Docker Compose deployment.
- A bounded, read-only HTTP load-test CLI (`nexora-load-test`) reports status counts and min/mean/p50/p95/max latency without mutating application data.
- Automated regression tests cover API authentication, production documentation exposure, trusted-proxy rate limiting, dashboard CSP, SQLite schema compatibility and restore locking; CI runs Python 3.11, 3.12, 3.13, Windows, Redis integration and Docker. Security automation adds CodeQL, Bandit, pip-audit and pull-request dependency review.

The AI agent endpoint can execute only registered tools that do not require explicit operator approval. It cannot run arbitrary shell commands or code; sensitive energy and robot simulation tools remain outside the model-callable allow-list. Provider requests may transmit prompts and tool arguments to the selected vendor and may incur charges.

## Future technology and patent intelligence

The adaptive 2026–2051 roadmap and append-only technology lifecycle registry are
available through `/api/v1/future/roadmap`, `/api/v1/future/technologies` and
`/api/v1/future/technologies/{id}/transition`. Patent metadata registration and
conservative triage are available through `/api/v1/future/patents` and
`/api/v1/future/patents/{id}/assessment`. See
[Future Technology Intelligence](docs/FUTURE_TECHNOLOGY_INTELLIGENCE.md).

Patent records are manually supplied metadata; no patent-office crawler, legal
opinion or freedom-to-operate determination is provided. Technology transitions
do not install plugins or operate hardware.

## Technology domains

AI and AGI research · Agent orchestration · Robotics and Physical AI · Quantum computing · Defensive cybersecurity · Biotechnology and Bio-AI · Spatial computing/XR · Digital twins · Brain-computer interfaces · Edge AI and IoT · Nanotechnology and advanced materials · Future energy · Space technology · Neuromorphic and photonic computing.

A domain appearing in the catalog does not mean its physical hardware, cloud provider, laboratory system or specialist software is already integrated. See [implementation status](docs/IMPLEMENTATION_STATUS.md) for the exact boundary.

## Full local technology gateway simulation stack

To run NEXORA-X together with an authenticated reference gateway for all 14 integration domains, generate a token and launch the simulation Compose overlay:

```powershell
$env:API_ACCESS_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:NEXORA_REFERENCE_GATEWAY_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose -f docker-compose.yml -f docker-compose.simulation.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.simulation.yml ps
```

The overlay connects all 14 bridge domains to the local reference gateway over the private Compose network. It validates authentication and protocol routing only; all responses explicitly state that no physical hardware was connected or executed. To stop this stack, run the same `docker compose -f ... -f ... down` command. Never use the simulator as a substitute for a vendor driver, hardware-in-the-loop test or safety certification.

## Local gateway protocol simulator

Install NEXORA-X, set a strong local gateway token, and start the simulator in a separate terminal:

```powershell
$env:NEXORA_REFERENCE_GATEWAY_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(48))")
nexora-reference-gateway
```

In the NEXORA-X API environment, set `NEXORA_BRIDGE_ROBOTICS_URL=http://127.0.0.1:9000` and `NEXORA_BRIDGE_ROBOTICS_TOKEN` to the same token, then restart the API. Repeat for other providers as needed. The simulator validates the same provider/operation contract and returns explicit `simulation` / `executed=false` results; it is not a hardware driver.

## Requirements

- Python 3.11+
- Internet access to install packages and use optional external integrations

## Run on Windows PowerShell

```powershell
git clone https://github.com/LiveMedia48/NEXORA-X-.git
cd NEXORA-X-
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
.\scripts\run.ps1
```

Run the test suite with `.\scripts\test.ps1`. The setup script creates the virtual environment, installs dependencies and copies `.env.example` to `.env` if needed. For a bounded read-only HTTP load check, run `nexora-load-test --url http://127.0.0.1:8000/health --requests 1000 --concurrency 20`; set `API_ACCESS_TOKEN` in the environment when testing an authenticated endpoint. Create a verified full-workspace backup with `scripts/backup.ps1`; it includes the identity database, every existing tenant database and a manifest. Restore a backup directory while the server is stopped with `scripts/restore.ps1 -BackupPath "backups\\nexora_YYYYMMDD_HHMMSS"`. The restore command requires typing `RESTORE`, validates every database and schema before restoring, then atomically replaces each destination database.

Open the dashboard at `http://127.0.0.1:8000/dashboard`.

## Multi-user accounts and roles

On a fresh database, create the first administrator exactly once:

```http
POST /api/v1/auth/bootstrap
Content-Type: application/json

{"email":"admin@example.com","password":"use-a-unique-password-at-least-12-characters"}
```

The response contains a bearer session token. Save it securely; the raw token is shown only once. Sign in later with `POST /api/v1/auth/login`, then send `Authorization: Bearer <access_token>` with API requests. Sessions expire after `SESSION_TTL_HOURS` (default 12) and can be revoked with `POST /api/v1/auth/logout`. Optional MFA uses `POST /api/v1/auth/mfa/setup`, then `POST /api/v1/auth/mfa/confirm`; the response displays one-time recovery codes. On subsequent sign-in, provide `otp_code` with the authenticator or recovery code. Disable MFA with `POST /api/v1/auth/mfa/disable`, supplying the current password and a valid second factor.

An administrator creates accounts with `POST /api/v1/auth/users` and assigns one of three roles:

- `viewer`: read-only API access.
- `operator`: read and write access to normal platform APIs.
- `admin`: operator access plus user/role/account management.

The last active administrator in each workspace cannot be demoted or disabled. User passwords are stored using PBKDF2-HMAC-SHA256; session tokens are stored only as SHA-256 hashes. The optional `API_ACCESS_TOKEN` remains a master/service credential. In production, keep it private and use HTTPS. Workspace data is stored in separate SQLite databases; each account can administer users only in its own workspace. Optional password recovery (SMTP), email verification, OpenID Connect SSO, SAML 2.0 SSO and SCIM 2.0 provisioning are implemented when their respective credentials, certificates, metadata and settings are configured. TOTP MFA is available when `MFA_ENCRYPTION_KEY` is configured.

## Enable API authentication

Generate a strong random token:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the generated value into your local, untracked `.env` file:

```dotenv
API_ACCESS_TOKEN=PASTE_YOUR_RANDOM_TOKEN_HERE
```

Restart the server. API requests accept either this master/service credential or a valid user session token:

```http
Authorization: Bearer YOUR_TOKEN
```

For normal interactive use, sign in through the multi-user account flow above and use the returned session token. The master token remains available for administration and service automation.

For production, set both:

```dotenv
APP_ENV=production
API_ACCESS_TOKEN=YOUR_LONG_RANDOM_TOKEN
```

The application refuses to start in production mode if the token is missing. Production first-admin bootstrap must include this master token; subsequent user login uses individual sessions. Keep the master token private and use HTTPS behind a correctly configured reverse proxy before exposing the service publicly. Development mode without a token is intended for localhost only.

Administrators can provision a new isolated workspace and its first administrator with `POST /api/v1/workspaces` using `name`, `owner_email` and `owner_password`. The new owner signs in separately; their records and user administration are isolated from the creating workspace. `GET /api/v1/workspaces/current` reports the active workspace.

## API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness check |
| `GET /ready` | Database integrity readiness check |
| `GET /api/v1/metrics` | Authenticated Prometheus request metrics |
| `GET /api/v1/system/database-schema` | Current SQLite schema version and applied migration history |
| `GET /api/v1/capabilities` | Technology catalog |
| `GET, POST /api/v1/storage/research-notes` | Persistent research notes |
| `POST /api/v1/agents/tasks` | Execute an allow-listed agent tool |
| `GET /api/v1/agents/tasks` | Recent durable task history |
| `GET /api/v1/agents/tasks/{task_id}` | Read a task result |
| `POST /api/v1/agents/workflows` | Run a bounded dependency-aware workflow DAG |
| `GET /api/v1/agents/workflows` | Workflow history |
| `GET /api/v1/agents/workflows/{workflow_id}` | Read workflow results |
| `POST /api/v1/agents/schedules` | Create a recurring interval-based agent job |
| `GET /api/v1/agents/schedules` | List recurring jobs |
| `PATCH /api/v1/agents/schedules/{job_id}` | Pause or resume a recurring job |
| `DELETE /api/v1/agents/schedules/{job_id}` | Delete a recurring job |
| `GET /api/v1/agents/schedules/{job_id}/runs` | Read scheduled execution history |
| `GET /api/v1/agents/permissions` | Tool permission list |
| `POST /api/v1/auth/bootstrap` | One-time initial administrator setup |
| `POST /api/v1/auth/login` | Create an expiring bearer session |
| `GET /api/v1/auth/me` | Current authenticated identity and role |
| `POST /api/v1/auth/logout` | Revoke current bearer session |
| `POST /api/v1/auth/password-reset/request` | Send a reset token by email (requires SMTP configuration) |
| `POST /api/v1/auth/password-reset/confirm` | Apply a single-use reset token and revoke all sessions |
| `POST /api/v1/auth/email-verification/request` | Send a verification link when the account needs verification |
| `POST /api/v1/auth/email-verification/confirm` | Confirm a single-use verification token |
| `GET /api/v1/auth/oidc/login` | Start the configured OpenID Connect authorization flow |
| `/api/v1/scim/v2/*` | SCIM 2.0 discovery plus Users and Groups provisioning/lifecycle APIs (requires `SCIM_TOKEN`) |
| `GET /api/v1/auth/oidc/callback` | Validate the OIDC response and create a NEXORA-X session |
| `GET /api/v1/auth/saml/metadata` | Publish configured SAML service-provider metadata |
| `GET /api/v1/auth/saml/login` | Start a SAML authentication request |
| `POST /api/v1/auth/saml/acs` | Validate the SAML response and create a NEXORA-X session |
| `GET /api/v1/workspaces/current` | Read the authenticated workspace |
| `POST /api/v1/workspaces` | Create an isolated workspace and its first administrator |
| `GET /api/v1/auth/mfa` | Read current account MFA status |
| `POST /api/v1/auth/mfa/setup` | Begin TOTP enrollment and return secret/otpauth URI |
| `POST /api/v1/auth/mfa/confirm` | Confirm enrollment and issue one-time recovery codes |
| `POST /api/v1/auth/mfa/disable` | Disable MFA after password and second-factor verification |
| `GET, POST /api/v1/auth/users` | List users / create user (admin only) |
| `PATCH /api/v1/auth/users/{user_id}/role` | Change user role (admin only) |
| `PATCH /api/v1/auth/users/{user_id}/status` | Disable or re-enable a user (admin only) |
| `POST /api/v1/ai/generate` | Explicit provider generation |
| `GET /api/v1/ai/providers` | Provider/model configuration inventory (no secrets; reachability not assumed) |
| `POST /api/v1/ai/generate/auto` | Policy-ordered generation using configured providers only |
| `POST /api/v1/ai/evaluate` | Bounded operator-supplied evaluation cases; may incur provider charges |
| `GET /api/v1/ai/tools` | Safe model-callable tool catalog (approval-required tools excluded) |
| `POST /api/v1/ai/agent-run` | Run a bounded AI tool-calling session with OpenAI, Anthropic or Gemini |
| `GET /api/v1/ai/models` | View provider inventory and registered model versions |
| `GET /api/v1/ai/benchmarks` | List versioned built-in smoke benchmark suites |
| `GET /api/v1/ai/metrics/runtime` | Workspace-scoped provider success/failure and latency metrics |
| `GET /api/v1/ai/models/{id}/health` | Same-suite evaluation quality and drift indicators |
| `POST /api/v1/ai/models/{id}/lifecycle` | Admin-only evaluation-gated lifecycle transition |
| `GET /api/v1/ai/models/{id}/lifecycle/history` | Read audited model lifecycle transition history |
| `POST /api/v1/ai/models` | Register a provider model/version (workspace admin) |
| `PATCH /api/v1/ai/models/{model_id}` | Enable or disable a registered model (workspace admin) |
| `POST /api/v1/ai/models/{model_id}/evaluate` | Run an operator-supplied evaluation suite and persist metrics |
| `GET /api/v1/ai/models/{model_id}/evaluations` | View persistent evaluation history |
| `GET /api/v1/ai/models` | View provider inventory and registered model versions |
| `POST /api/v1/ai/models` | Register a provider model/version (workspace admin) |
| `PATCH /api/v1/ai/models/{model_id}` | Enable or disable a registered model (workspace admin) |
| `POST /api/v1/ai/models/{model_id}/evaluate` | Run a bounded operator-supplied evaluation suite and persist metrics |
| `GET /api/v1/ai/models/{model_id}/evaluations` | View persistent evaluation history |
| `POST /api/v1/digital-twins/state` | Save twin state |
| `GET /api/v1/digital-twins/{twin_id}` | Read twin state |
| `GET /api/v1/digital-twins/{twin_id}/history` | Read twin snapshot history |
| `POST /api/v1/simulations/energy-balance` | Energy balance simulation |
| `POST /api/v1/hardware/robot-simulator` | Software-only robot demo |
| `POST /api/v1/quantum/circuit-validation` | Quantum statevector simulation (up to 12 qubits) |
| `POST /api/v1/biotech/dna/analyze` | Basic DNA sequence analysis |
| `POST /api/v1/edge-iot/telemetry/validate` | IoT telemetry validation |
| `POST /api/v1/spatial/transforms/compose` | 3D rigid transform calculation |
| `POST /api/v1/space/orbits/circular` | Ideal circular Earth orbit calculation |
| `POST /api/v1/bci/eeg/bandpower` | Offline EEG frequency-band power estimation |
| `POST /api/v1/advanced-computing/lif-neuron` | Neuromorphic LIF neuron simulation |
| `POST /api/v1/advanced-computing/photonic-mzi` | Ideal photonic Mach-Zehnder interferometer |
| `POST /api/v1/materials/xrd/d-spacing` | Bragg-law XRD d-spacing calculation |
| `POST /api/v1/security/baseline` | Defensive configuration checklist |
| `POST /api/v1/security/code-audit` | Static source code security audit (no execution) |
| `GET /api/v1/security/audit-events` | Persistent security audit events |
| `GET /api/v1/system/diagnostics` | Basic runtime diagnostics |

## Docker deployment

A production-oriented Docker Compose configuration is included. It binds only to `127.0.0.1`, runs as a non-root user, uses a persistent database volume and requires a strong API token.

```powershell
$env:API_ACCESS_TOKEN = (py -3.11 -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose up -d --build
```

Open `http://127.0.0.1:8000/dashboard`; enter the generated token in the dashboard. Keep the token in your terminal/session and do not commit it. See [deployment guide](docs/DEPLOYMENT.md).

### Persistent scheduled agent jobs

Create an interval schedule with `POST /api/v1/agents/schedules`:

```json
{
  "agent_name": "research-agent",
  "tool_name": "circular_orbit",
  "input_data": {"altitude_km": 400},
  "interval_seconds": 3600,
  "max_attempts": 3
}
```

Intervals are bounded to 30 seconds–30 days. Sensitive tools still require explicit approval when the schedule is created. The standalone `nexora-worker` process enqueues due jobs transactionally before claiming tasks; run it continuously to execute schedules. Each occurrence is recorded once, and missed intervals are skipped rather than creating an unbounded catch-up backlog. Pause/resume with `PATCH /api/v1/agents/schedules/{job_id}` and `{"enabled":false}` or `{"enabled":true}`; inspect runs at `GET /api/v1/agents/schedules/{job_id}/runs`.


## AI model lifecycle governance

Registered models start in development. An administrator can move a model to candidate and then production only after its latest evaluation run has zero failed cases and meets AI_MODEL_PROMOTION_MIN_PASS_RATE (default 0.90). Only one model per provider can be in production; promoting a replacement moves the previous production model to candidate. Disabling a production model also demotes it to candidate. Every stage change records actor, timestamp and reason. Set AI_MODEL_PROMOTION_MIN_PASS_RATE in the environment to tune the threshold between 0.50 and 1.00.

## Encrypted workspace backups

Set BACKUP_ENCRYPTION_PASSPHRASE in the PowerShell session before running scripts/backup.ps1 and use the same passphrase when running scripts/restore.ps1. Backups are written as .nxbak archives encrypted with AES-256-GCM and PBKDF2-HMAC-SHA256 key derivation. Use a long unique passphrase and store it separately from the backup file. If the passphrase is lost, the encrypted backup cannot be restored. This encrypts backup archives only; live SQLite database files still require operating-system or volume-level encryption.

## SCIM 2.0 identity provisioning

Set a separate high-entropy SCIM_TOKEN (at least 32 characters) and SCIM_WORKSPACE_ID to an existing workspace. Register the base URL https://your-host.example/api/v1/scim/v2 with your identity provider and expose it only over HTTPS. SCIM Users and Groups support discovery, create/list/get/replace/patch/delete, filtered user/group listing and group membership updates. New users receive the viewer role and a random undisclosed password; existing accounts are linked only within the configured workspace and only when email is already verified. Deactivation revokes sessions.

Optional role mapping is controlled by the server-side SCIM_ROLE_MAPPING JSON allow-list, mapping stable SCIM group externalIds to viewer, operator or admin, for example:

```json
{"group-operators":"operator","group-admins":"admin"}
```

Role mapping uses SCIM externalId rather than mutable displayName. Group membership alone does not grant privileges unless this allow-list is configured. Admin elevation is therefore explicit and operator-controlled; the last active workspace administrator cannot be demoted. SAML 2.0 service-provider endpoints are included; production use requires the tenant's IdP metadata, signing certificate, attribute mapping and validation against that IdP.

## API keys and external services

Before enabling MFA, generate a Fernet key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and set `MFA_ENCRYPTION_KEY` in the server's untracked `.env`. Back up this key securely and keep it unchanged across deployments; losing it prevents decryption of enrolled authenticator secrets.

The local foundation runs without API keys or paid subscriptions. To use a real local model, install Ollama, pull a model (for example `ollama pull qwen2.5:3b`), and select `ollama` in the dashboard. The Ollama adapter accepts loopback URLs only. Set `AI_PROVIDER_ORDER` to a JSON array such as `[\"openai\",\"anthropic\",\"gemini\",\"ollama\"]` to control automatic fallback. Only configured providers are attempted; provider reachability is checked only by an actual request. `POST /api/v1/ai/evaluate` sends each supplied prompt to the selected provider and may incur charges. When an optional module uses an external AI provider, cloud platform, database, robot, XR/BCI device or other service, each installer/developer must provide their own credentials, SDKs, drivers and permissions. Store real values only in your local, untracked `.env`; never commit secrets or expose provider keys in frontend code.

## Security principles

- Least-privilege permissions for agents and integrations.
- No embedded personal API keys or default secrets.
- Validate inputs and audit security-relevant actions.
- Clearly label experimental and simulated capabilities.
- Require explicit operator approval and safety controls before autonomous actions can affect real-world devices.
- Do not expose development mode without authentication to a public network.

## License

Licensed under **GNU Affero General Public License v3.0 only (AGPL-3.0-only)**. See [LICENSE](LICENSE). Copyright © 2026 Mani Thrissur 48. The software license does not automatically grant rights to use project names, logos or trademarks.

## Contributions

Contributions are welcome under AGPL-3.0-only. Do not submit API keys, passwords, access tokens, private datasets or confidential material.


## Project documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Hardware drivers and device safety](docs/HARDWARE_DRIVERS.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Implementation status](docs/IMPLEMENTATION_STATUS.md)
- [Operations runbook](docs/OPERATIONS_RUNBOOK.md)
- [Security policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)


### Durable agent queue

`POST /api/v1/agents/queue` persists tasks as queued. `POST /api/v1/agents/queue/run-next` atomically claims and executes one task. A standalone polling worker is also available: run `nexora-worker` to continuously process the durable queue, or `nexora-worker --once` to process at most one task. Worker leases expire and are recovered with a bounded attempt count; stale workers cannot commit results after a task has been reclaimed. Queued tasks persist across restarts. `POST /api/v1/agents/tasks/{task_id}/cancel` cancels queued work; `POST /api/v1/agents/tasks/{task_id}/retry` requeues failed work. Existing task submission remains synchronous for compatibility.

## Running parallel workers

Run `python -m nexora.agents.worker --concurrency 4` to start four queue consumers in one process. Docker Compose includes an optional worker service with two consumers: `docker compose --profile workers up -d`; scale it on the same host with `docker compose --profile workers up -d --scale nexora-worker=3`. All worker containers must use the same local persistent volume. SQLite multi-worker coordination is intended for a single host/local disk; do not place the SQLite database on NFS or use it for multi-host coordination. For distributed queue delivery, configure POSTGRES_QUEUE_URL and use the optional PostgreSQL Compose profile described in docs/DEPLOYMENT.md. PostgreSQL stores queue tasks only; tenant application data and identity remain SQLite and still require a shared application-storage migration before horizontally scaling the full API/identity plane.


## Universal hardware connectivity

NEXORA-X includes configurable Bluetooth Classic/BLE, USB serial/HID, Wi-Fi/Ethernet TCP/UDP/HTTPS, UVC video capture (including HDMI-to-USB capture cards), OS audio-input metering, industrial protocols and vendor plugin adapters. See [Universal Hardware Connectivity](docs/UNIVERSAL_HARDWARE_CONNECTIVITY.md) and [Hardware Driver Guide](docs/HARDWARE_DRIVERS.md). These are protocol adapters, not automatic compatibility with every device: exact model, firmware, interface profile and command contract must be configured and later verified on real hardware.


### Local hardware discovery

Use `nexora-hardware-discover --json` to list local network interfaces, serial ports, USB HID devices and OS audio devices without sending commands. BLE advertisement scanning (`--scan-bluetooth`), video capture-device identification (`--probe-video`) and multicast-only mDNS/SSDP service discovery (`--scan-network-services`) are separate explicit options. The authenticated `/api/v1/technology/discovery` endpoint also exposes these local inventory results; active probes require an administrator. See [Technology Interoperability](docs/TECHNOLOGY_INTEROPERABILITY.md) and [Universal Hardware Connectivity](docs/UNIVERSAL_HARDWARE_CONNECTIVITY.md).


## Recent implementation additions (0.38.0–0.41.0)

- OpenAI-compatible inference gateways (local and hosted), with endpoint transport restrictions.
- Persistent user-scoped knowledge graph and caller-supplied vector retrieval.
- Bounded linear state-space simulation for digital-twin modelling.
- Workspace research source provenance and human-reviewed evidence claims.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) and the focused
guides: [OpenAI-compatible provider](docs/OPENAI_COMPATIBLE_PROVIDER.md),
[knowledge graph/vector memory](docs/KNOWLEDGE_GRAPH_VECTOR_MEMORY.md),
[state-space simulation](docs/STATE_SPACE_SIMULATION.md), and
[research evidence](docs/RESEARCH_EVIDENCE.md).

**Verification note:** Automated tests for these newest additions are pending.
Their presence in the repository does not imply that external providers are
configured, that embeddings are generated, that simulation models are
validated, or that hardware has been connected.


- Optional signed extension execution through a constrained Docker/Podman OCI runner; see [extension sandbox](docs/EXTENSION_SANDBOX.md).

**Current verification state:** the 0.38.0–0.42.0 additions have implementation and API/dashboard wiring in the repository, but their automated test pass is pending. See [implementation status](docs/IMPLEMENTATION_STATUS.md) for exact capability boundaries.


- Provider-neutral embeddings and semantic vector search through OpenAI, Ollama, Gemini or OpenAI-compatible endpoints.
- Multi-provider AI tool calling with bounded safe-tool execution across five backend families.

See [embedding provider setup](docs/EMBEDDING_PROVIDERS.md) and
[implementation status](docs/IMPLEMENTATION_STATUS.md).

**Verification note:** automated tests for the 0.43.0–0.44.0 additions are
pending; external model connectivity and output behavior have not been
certified by this code-only implementation pass.


- Digital-twin snapshots can seed bounded state-space simulation without changing stored state.
- Embedding-model consistency is enforced per named vector index.
- Dashboard exposes the multi-provider safe AI tool agent.



- Dashboard now includes memory, technology evolution, future technology and patent-intelligence workflows, alongside AI model registry and evaluation.



- Optional Qdrant backend for larger vector-memory deployments; SQLite remains the default. See [Qdrant backend configuration](docs/QDRANT_VECTOR_BACKEND.md).



- Search Crossref and arXiv scholarly metadata, then import selected publications into the evidence registry with source provenance. See [research evidence](docs/RESEARCH_EVIDENCE.md).



## 0.48.0

Research discovery, AI provider connectivity and safer provider transport are integrated into the platform. Selected Crossref/arXiv records can be imported into workspace evidence, and AI agents can perform bounded read-only publication searches. See [research evidence](docs/RESEARCH_EVIDENCE.md).


- Signed OCI extensions can optionally use an explicit host-side capability broker for workspace memory/research, bounded simulation, AI inference, read-only hardware inventory and pending two-person hardware approval requests. Physical write execution and arbitrary outbound networking remain unavailable to extension processes. See [extension sandbox and broker](docs/EXTENSION_SANDBOX.md).



## 0.49.0

Signed OCI extensions can now call a small, explicitly granted set of NEXORA-X host capabilities through a bounded JSON-lines broker. Hardware write requests only create pending two-person approvals; no extension can directly execute a physical write. See [extension sandbox and capability broker](docs/EXTENSION_SANDBOX.md).
