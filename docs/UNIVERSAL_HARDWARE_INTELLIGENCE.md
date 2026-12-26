# Universal Hardware Intelligence

## Scope

The subsystem adds an evidence-based device identity layer on top of the existing
NEXORA-X hardware drivers and safe discovery inventory. It deliberately separates
OS enumeration, identification, protocol metadata, vendor research planning,
driver proposals, and physical operations.

## API

All routes are under `/api/v1/hardware-intelligence` and inherit the application's
normal authentication, role and rate-limit middleware.

- `GET /discover`: local OS metadata inventory only by default; optional USB descriptor, mDNS and SSDP probes require explicit query flags and bounded timeouts.
- `POST /probe/ble-gatt`: connect to one explicitly named BLE address and enumerate GATT descriptors; no characteristic values are read.
- `GET /protocols`: provider-independent protocol family catalog.
- `GET /devices`: locally persisted device profiles.
- `POST /identify`: submit an observation and store its profile.
- `POST /ai-analyze`: request a provider-backed AI hypothesis; it never changes a profile and excludes unique serial/MAC identifiers.
- `POST /catalog`: register an unverified manufacturer/model entry with an official HTTPS source.
- `GET /devices/{profile_id}/research-plan`: create official-source research queries.
- `POST /driver-proposals`: create a non-executable adapter proposal.
- `POST /devices/{profile_id}/verify`: record an operator's verification decision.

## Identification policy

No model is inferred from a transport name, generic device description, or partial
identifier. A profile remains `unknown` unless a candidate knowledge-base entry
matches at high confidence and includes strong identity evidence. Confidence is
not a probability of safety or compatibility. AI suggestions are explicitly unverified hypotheses and cannot be promoted to a verified identity automatically. All evidence is retained with its
source and confidence.

## Safety boundary

Discovery is read-only by default. BLE advertisement scanning and video capture probing remain explicit opt-ins in the lower-level discovery CLI. USB descriptor enumeration, mDNS and SSDP probes are also opt-in; BLE GATT requires an explicitly supplied address. This API does not pair devices,
open arbitrary network endpoints, capture audio/video, send commands, update
firmware, install drivers, or activate outputs. Driver proposals are inert text
artifacts and always require operator review. The existing hardware driver
approval and qualification controls remain the only route to physical operations.

## Protocol catalog

The catalog includes USB, HID, Bluetooth Classic SDP/RFCOMM, BLE GATT, mDNS/DNS-SD,
SSDP/UPnP, serial, TCP, UDP, HTTP, MQTT, Modbus, OPC UA, SCPI, CAN, OSC, Art-Net,
sACN, MIDI, SNMP, UVC and audio I/O. A catalog entry is a protocol capability
description, not proof that a matching adapter or vendor implementation exists.

## Knowledge base

Vendor catalog candidates must include an official HTTPS source URL and remain unverified until an operator checks the exact model and source. Unknown observations cannot be promoted to verified without manufacturer/model evidence. Profiles are stored as schema-versioned JSON. Set `NEXORA_HARDWARE_KB_PATH` to
choose a persistent path writable by the application service. Without it, profiles
are process-local. Use an encrypted/managed persistent database before operating
a multi-node production deployment. Do not store secrets or personal data in
device evidence.

## Validation

Run `pytest tests/test_hardware_intelligence.py tests/test_hardware_discovery.py`.
Mock observations are sufficient to test identification and workflow boundaries;
real vendor integrations still require device-specific documentation and
hardware-in-the-loop qualification.
