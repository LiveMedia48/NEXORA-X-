# NEXORA-X Universal Discovery and Adaptive Interface

This branch adds persistent device profiles and capability-driven dashboards to the existing hardware-intelligence foundation.

## Included
- SQLite persistence for hardware profiles, isolated by workspace.
- Per-user, per-workspace, per-device dashboard layout persistence.
- Existing local read-only discovery observations can be converted to device profiles.
- Capability-driven UI composition from explicit telemetry and operation descriptors.
- Intent filtering, component ordering/visibility and responsive light-first adaptive workspace.
- Unknown identity remains unknown; no invented sensors, values or controls.
- Physical operations are described only. This UI never executes them.

## Capability descriptor examples
- `capabilities.telemetry[]`: id, label, readable=true, unit, source, value_type, status.
- `capabilities.operations[]`: id, kind=operation or writable=true, available, authorized, required_role, safety_classification.
- `protocols[]`: discovered protocol names.

A JCB profile without an explicit engine-temperature descriptor will not display an engine-temperature reading. A descriptor does not imply live telemetry; values remain empty until an authenticated source supplies them.

## API
- POST /api/v1/hardware-intelligence/discover/identify
- GET /api/v1/hardware-intelligence/devices
- GET /api/v1/hardware-intelligence/devices/{profile_id}/dashboard?intent=...
- GET /api/v1/hardware-intelligence/devices/{profile_id}/capabilities
- POST /api/v1/hardware-intelligence/devices/{profile_id}/capabilities (administrator evidence registration; descriptors stay partial and operations disabled)
- PUT /api/v1/hardware-intelligence/devices/{profile_id}/dashboard/layout
- POST /api/v1/hardware-intelligence/agents/ingest (HMAC-signed client agent only)
- GET /api/v1/hardware-intelligence/agents/hosts
- GET /api/v1/hardware-intelligence/devices/{profile_id}/telemetry
- GET /adaptive

## Limits requiring further work
Local host discovery supports OS-backed USB and PCIe inventory on Linux, Windows Plug-and-Play USB/PCI identifiers, macOS System Profiler USB/PCI inventory, and optional BLE/UVC/network probes. Remote clients can enroll the restricted HMAC-signed agent described in UNIVERSAL_HARDWARE_CONNECTIVITY.md; it uploads inventory and optional vendor-adapter telemetry only, never remote commands. Manufacturer-specific JCB/vehicle/PLC/medical/robotics adapters, proprietary SDKs, device-specific telemetry decoding and hardware-in-the-loop qualification still require actual specifications and equipment. SQLite persistence is shared across workers on one host; multi-host persistence depends on the separate PostgreSQL application-storage migration.

Run `pytest -q tests/test_adaptive_ui.py tests/test_hardware_intelligence.py tests/test_hardware_probes.py` and `node --check nexora/dashboard/adaptive.js`. Mock tests do not replace physical-device qualification.


## Dashboard integration and software validation

- The primary `/dashboard` now uses the light-first responsive operations shell with Light, Dark and System themes.
- Its Hardware & Devices section shows configured hardware records without claiming that configuration means physical connectivity.
- The sidebar links directly to `/adaptive`, the capability-driven device workspace.
- Adaptive component visibility controls remain usable while a component is hidden; component order and visible component IDs can be saved per user and workspace.
- Identity confidence is sanitized before rendering. Invalid or non-finite confidence values become zero rather than breaking the dashboard.
- Administrator identity verification records a separate administrator-attestation evidence item. It does not rewrite the verification state or provenance of original discovery evidence.
- CI validates Python compilation, the full pytest suite, and JavaScript syntax for both dashboard scripts.

The software CI is intended to validate simulated and API behavior. It does not certify physical device identity, telemetry, vendor SDK compatibility or hardware safety.

- Capability registration requires an HTTPS source URL and administrator evidence note. It creates partial descriptors only; no driver is installed and no operation is enabled.
- Authenticated agent telemetry is workspace-bound, replay-protected, UTC-normalized and displayed as live for 120 seconds, then stale.
