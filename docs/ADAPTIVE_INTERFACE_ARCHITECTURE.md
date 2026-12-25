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
- PUT /api/v1/hardware-intelligence/devices/{profile_id}/dashboard/layout
- GET /api/v1/hardware-intelligence/adaptive

## Limits requiring further work
Discovery currently runs on the NEXORA-X host. Remote-client hardware needs a separately enrolled, least-privilege hardware agent; the current heartbeat agent does not expose remote devices. Windows PCIe/USB and macOS IOKit collectors, manufacturer-specific JCB/vehicle/PLC/medical/robotics adapters, proprietary SDKs, device-specific telemetry decoding and hardware-in-the-loop qualification require actual specifications and equipment. SQLite persistence is shared across workers on one host; multi-host persistence depends on the separate PostgreSQL application-storage migration.

Run `pytest -q tests/test_adaptive_ui.py tests/test_hardware_intelligence.py tests/test_hardware_probes.py` and `node --check nexora/dashboard/adaptive.js`. Mock tests do not replace physical-device qualification.
