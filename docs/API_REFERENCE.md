# NEXORA-X API reference

## API compatibility and versioning

All supported application endpoints use the explicit /api/v1 prefix. The service also returns X-NEXORA-API-Version: v1 on responses, including authentication and validation errors. The package release version shown by the root endpoint and OpenAPI metadata is not the API major version.

A future incompatible contract change must be introduced under a new major prefix (for example /api/v2); do not silently repurpose or remove v1 fields. Additive optional response fields and new endpoints are the preferred compatible evolution path.

In non-production environments, FastAPI publishes /docs, /redoc, and /openapi.json. These documentation endpoints are disabled in production by default. This file records the stable API groups and security contract; the generated OpenAPI document remains the machine-readable source for exact request/response schemas.

## Authentication and authorization

- Protected API requests use Authorization: Bearer token.
- API_ACCESS_TOKEN is a high-privilege service credential and maps to the system administrator principal. Do not distribute it to ordinary users.
- User bearer tokens are checked against the identity/session store and carry a workspace and role.
- Roles are ordered viewer < operator < admin. Read operations require viewer; mutating operations require operator unless a route applies a stricter administrator check.
- User administration, workspace creation, model registration/lifecycle administration, and provider probes require administrator privileges.
- SCIM uses its own SCIM_TOKEN and is scoped to SCIM_WORKSPACE_ID.
- Login, bootstrap, password recovery, email verification, and configured OIDC/SAML entry points are intentionally public entry points with their own proof/credential checks.
- Unauthenticated development access is permitted only to loopback peers (and the in-process test client). Non-local development access requires a bearer token. Production requires API_ACCESS_TOKEN at startup.
- Workspace context is established from the authenticated principal before endpoint execution. Resource handlers must continue to scope reads and writes to that workspace or owner.

## Response and validation conventions

Successful JSON responses retain their endpoint-specific schemas. FastAPI request validation uses HTTP 422 with a detail array; each item contains loc, msg, and type. The application deliberately omits rejected input values from validation responses. Authentication failures return 401 with WWW-Authenticate: Bearer; insufficient roles return 403; unavailable configured services return 503; rate limiting returns 429 and Retry-After.

Dashboard clients should display every validation item and its field path rather than flattening the array to [object Object]. Responses are marked Cache-Control: no-store.

## System status and operational progress

### GET /api/v1/system/status

Returns a point-in-time, sanitized snapshot for the dashboard:

- modules.ai: configured AI providers and their reachability state. Configuration is not a live provider probe.
- modules.agents: available permission catalogue and selected queue backend.
- modules.hardware: configured devices and connection: not_checked. A device is not reported connected until its explicit health check runs.
- modules.research: installed capability catalogue count.
- modules.integrations: integration registry and configured external bridges. Bridge configuration is not a successful external connection.
- jobs.tasks: recent task identifiers, state, retry counts and progress. Task input and result payloads are intentionally excluded.
- jobs.workflows: recent workflow state and completed/total step counts.

The dashboard refreshes this endpoint periodically while the tab is visible and on return to the tab/network. Job progress is based on persisted task/workflow states; running tasks do not receive an invented percentage when the worker does not publish incremental progress.

## Endpoint groups

API routes below are prefixed with /api/v1. The liveness and readiness probes are root-level routes. The reviewed inventory contains 141 versioned API route definitions across the core, platform and future-intelligence routers plus the application-level capability and system-status routes.

| Group | Endpoint family | Purpose |
|---|---|---|
| System | Root: /health, /ready; API: /metrics, /system/diagnostics, /system/status, /capabilities | Liveness, readiness, metrics and operational status |
| Identity | /auth/*, /workspaces/*, /scim/v2/* | Login, sessions, MFA, recovery, SSO, workspace and SCIM lifecycle |
| Agents | /agents/tasks*, /agents/queue*, /agents/workflows*, /agents/schedules*, /agents/permissions | Task execution/queueing, workflow orchestration and recurring jobs |
| AI | /ai/* | Provider generation, tool agents, provider probes, model registry, evaluation and runtime metrics |
| Hardware | /hardware/* | Device inventory, health, capabilities, approval requests and approved operations |
| Integrations | /integrations, /integrations/bridges/* | Provider registry, bridge configuration and allow-listed bridge operations |
| Digital twins | /digital-twins/* | State snapshots, history and read-only simulation |
| Research and knowledge | /research/*, /storage/research-notes, /platform/* | Research records, evidence, knowledge graph, vector memory and memory |
| Simulation and science | /simulation/*, /simulations/*, /quantum/*, /biotech/*, /bci/*, /space/*, /materials/*, /spatial/*, /advanced-computing/*, /edge-iot/* | Bounded scientific calculations and simulations |
| Security | /security/* | Audit events, code audit and defensive configuration baseline |
| Future intelligence | /future/* | Roadmap, technology lifecycle and patent triage |

## Dashboard contract

The dashboard is served from /dashboard and loads its same-origin JavaScript from /dashboard.js. All visible data-action controls are bound to a named action function. The dashboard uses textContent for API output, avoiding HTML interpretation of server-provided strings. The bearer token is held in the current page only and is not written to local/session storage.

The responsive layout retains the existing dark control-center design. Result regions announce updates to assistive technology, form controls receive accessible names, keyboard focus is visible, and reduced-motion preferences are honored.

## External integration lifecycle and safety

External bridge destinations and credentials are server-side configuration only; callers cannot supply a URL or arbitrary request path. Remote bridge URLs require HTTPS and a bearer token. Private HTTP is allowed only for loopback or an exact operator allow-listed hostname. Redirects are disabled, requests have bounded timeouts, and bridge responses must be JSON objects. Each provider exposes a fixed operation allow-list. Operations classified as state-changing require explicit approval; a configured endpoint is never treated as connected without a health operation.

## Testing

Run the complete suite with Python 3.11+ using python -m pip install -e ".[dev]" followed by pytest -q.

The CI workflow runs the repository regression suite and the configured platform/integration jobs. Live cloud providers, external identity providers and physical devices still require deployment credentials and hardware-in-the-loop checks.
