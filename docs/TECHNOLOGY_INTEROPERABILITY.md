# Technology interoperability engine

## Purpose

The interoperability layer adds a common, versioned vocabulary for technology
profiles and a read-only local platform inventory. It complements (and does not
replace) the existing `nexora.hardware.discovery`, `nexora.hardware.drivers`,
`nexora.hardware.transports`, `nexora.hardware.qualification`,
`nexora.integrations.registry` and signed extension runtime.

## API

- `GET /api/v1/technology/inventory`: operating-system, architecture, CPU
  summary, motherboard/system identity, BIOS metadata and platform-supported
  PCIe/USB identifiers.
- `GET /api/v1/technology/profiles`: list registered technology profiles.
  Optional filters: `category` and `status`.
- `GET /api/v1/technology/discovery`: enumerate local serial, USB-HID, audio, network-interface and optional BLE/video devices. BLE and video probes are opt-in and administrator-only; they do not pair devices or read audio/video. Optional network discovery sends bounded mDNS/DNS-SD and SSDP M-SEARCH multicast probes only; it does not scan unicast hosts or contact discovered service endpoints.
- `POST /api/v1/technology/profiles`: register a JSON-compatible profile.
  Administrator role is required. Registration is audited.

The profile schema records manufacturer, product/model/version, supported
protocols/APIs, SDK and driver references, a capability manifest, dependencies,
compatibility status, security classification, qualification status,
documentation evidence and last verification date. Unknown future capability
names are preserved in the manifest; unknown top-level schema fields are
rejected to avoid silently accepting misspelled metadata.

## Compatibility labels

- `verified`: a named version was checked against authoritative evidence and
  relevant qualification tests. The model rejects this label unless the profile
  includes verified documentation evidence from at least two independent HTTP(S)
  hosts, each with confidence of at least 0.8, qualification status `qualified`,
  and a verification date. Embedded credentials in evidence URLs are rejected.
- `unknown`: identity or compatibility has not been established; no support is implied. This is the default for unclassified profiles.
- `partial`: only a documented subset is supported.
- `experimental`: prototype, incomplete or not yet qualified.
- `unsupported`: no supported adapter is available.

The registry does not infer vendor compatibility from a brand name. Each
profile must provide evidence URLs, versions, confidence and verification
metadata. Evidence values are declarations and must be independently reviewed;
they are not cryptographically authenticated by this first implementation.

## Platform collectors and limits

- Linux: reads selected SMBIOS/DMI values from `/sys/class/dmi/id`, PCI IDs
  from `/sys/bus/pci/devices`, and USB descriptors from
  `/sys/bus/usb/devices`.
- Windows: uses fixed, non-user-controlled PowerShell CIM queries for system,
  baseboard, processor, BIOS and bounded PCI/USB PnP identifiers. Raw PnP
  instance IDs are never returned.
- macOS: uses fixed `system_profiler` queries for hardware summary and bounded
  USB/PCI inventory. Only an explicit allow-list of non-serial fields is returned.

Collection is bounded and read-only. Serial numbers, private keys, firmware
contents, arbitrary chipset registers, voltage controls and BIOS write
interfaces are not collected or exposed. The Windows/macOS collectors expose OS-provided identifiers only; they do not read arbitrary chipset registers, firmware or private device state. CPU detail may be
unavailable on some Linux systems. Access to SMBIOS/DMI may be restricted by
the OS or virtual machine.

The hardware inventory also includes sanitized Windows PCI/USB PnP identifiers and macOS USB/PCI System Profiler metadata. Optional DNS-SD/mDNS and SSDP discovery is restricted to bounded multicast probes; it does not scan unicast hosts or contact discovered services.

This is an inventory, not a driver installer, hardware-control service,
firmware flasher, or safety certification.

## Registry lifecycle boundary

Profiles registered through the API currently live in the API process memory
and are lost on restart; multi-worker deployments do not share this registry.
Do not treat this initial registry as a durable source of truth. A later
persistence migration must add workspace ownership, schema migrations,
optimistic versioning, signed vendor evidence, revocation history and
cross-worker consistency before production profile authoring is enabled.

## Security and qualification

Default discovery does not scan the network. Optional administrator-triggered mDNS/SSDP discovery uses multicast only and does not contact discovered endpoints. Discovery does not pair Bluetooth devices, open arbitrary
device handles, load drivers or issue device commands. The existing hardware
transport layer remains responsible for exact protocol allow-lists and
two-person approval for physical writes. A passing metadata collector or
profile registration is not proof of a real device connection.

Run focused tests:

```powershell
python -m pytest tests/test_technology_interoperability.py tests/test_hardware_discovery.py
```

Real hardware qualification must be performed separately on the exact
manufacturer/model/firmware combination using documented interfaces and
supervised hardware-in-the-loop testing.
