# Physical hardware driver framework

NEXORA-X supports operator-configured physical device connections. This framework is ready for device-specific configuration; it does not auto-scan networks, open serial ports at startup, or execute commands merely because a device appears in inventory.

## Supported transports

| Driver | Intended equipment | Operations |
|---|---|---|
| `modbus-tcp` | PLCs, meters, industrial I/O | Holding/input registers, coils, approved writes |
| `scpi-tcp` | Bench instruments, power supplies, spectrum analyzers | Allow-listed identification/measurement queries and approved setpoints/output control |
| `mqtt` | IoT gateways, sensors, energy systems | Approved JSON publish within a mandatory topic prefix |
| `opcua` | Industrial automation, digital twins | Read/write only for explicitly allow-listed node IDs |
| `serial-json` | Microcontrollers and embedded controllers | Newline-delimited JSON request/response |
| `http-json` | HTTPS vendor/device gateways | Health, read and approved command API |
| `ble-gatt` | Bluetooth Low Energy sensors and peripherals | Allow-listed GATT characteristic reads and approved writes; no scanning/pairing |
| `can-bus` | CAN / SocketCAN / USB-CAN adapters | Bounded frame receive and allow-listed, approved classic-CAN transmit |
| `osc-udp` | Digital mixers, audio processors, control surfaces and networked AV systems | Allow-listed OSC address output over UDP; delivery is not acknowledged |
| `artnet` | Lighting consoles, DMX nodes and fixtures | Approved ArtDMX output to allow-listed universes; delivery is not acknowledged |
| `sacn` | E1.31 lighting networks and DMX gateways | Approved sACN E1.31 output to allow-listed universes; delivery is not acknowledged |
| `midi` | MIDI controllers, synthesizers, interfaces and show-control systems | Approved allow-listed MIDI messages to one exact output port |
| `plugin` | Manufacturer-specific SDKs | Installed Python entry-point driver |

Install the optional packages with:

```powershell
python -m pip install -e ".[hardware]"
```

The production Docker image includes the hardware, SAML and SQLCipher extras. Serial equipment still requires the appropriate operating-system device mapping and user permissions.

For a Linux USB/serial device, use the optional `docker-compose.hardware.yml` override after the device is connected and its host path is known:

```powershell
$env:NEXORA_SERIAL_DEVICE = "/dev/ttyUSB0"
$env:NEXORA_SERIAL_GID = "20"
docker compose -f docker-compose.yml -f docker-compose.hardware.yml up -d
```

Configure the container-side serial endpoint as `/dev/nexora-serial`. The override maps only the explicitly supplied device. On Windows, direct COM ports are supported when running NEXORA-X natively; Docker Desktop does not automatically expose a Windows COM port as a Linux serial device. For WSL2, attach the USB device to WSL first, then use its `/dev/ttyUSB*` path.


## Configure devices

Copy `examples/hardware/devices.example.json` to a protected deployment file and set its JSON content as `NEXORA_HARDWARE_DEVICES`. The value is an array of device objects with unique IDs, one of the 14 core domain names or the optional `pro-av` domain, a driver, operator-owned endpoint, timeout and optional settings. Set `workspace_id` to scope a device to one workspace; it defaults to `default`. All roles, including administrators, see and control only devices assigned to their own workspace.

A minimal Modbus TCP entry:

```json
{"id":"plc-1","domain":"edge-iot","driver":"modbus-tcp","endpoint":"192.0.2.10","port":502,"unit_id":1,"enabled":true,"settings":{"allow_writes":false}}
```

For OPC UA, configure exact node IDs in `settings.node_allowlist`. For MQTT, configure a non-empty literal `topic_prefix`; topic matching is path-segment bounded (for example, `nexora/energy/` does not permit `nexora/energy-evil/`). Use `password_env: "MQTT_PASSWORD"` with `MQTT_PASSWORD` supplied by Vault or a mounted secret. For HTTPS device APIs, use `token_env: "NEXORA_DEVICE_API_TOKEN"`; never place a token in the JSON device configuration. The API token and MQTT password are supported by the Vault allow-list. For serial firmware, list exact command identifiers in `settings.command_allowlist`; the `command` operation rejects every command not on that list and still requires both `allow_writes=true` and a completed two-person approval. Example: `"command_allowlist": ["set_led"]`. Example Modbus range syntax: `"write_register_ranges": [[100, 110]]`; example SCPI safety settings: `"scpi_max_voltage": 24, "scpi_max_current": 5, "allow_output_enable": false`.

## API and dashboard

- `GET /api/v1/hardware/devices`: list configured devices without connecting.
- `GET /api/v1/hardware/devices/{id}/capabilities`: list driver operations and restrictions.
- `POST /api/v1/hardware/devices/{id}/health`: make an explicit connection/health check.
- `POST /api/v1/hardware/devices/{id}/operations`: invoke read-only/non-write operations; inline write approval is rejected.
- `POST /api/v1/hardware/devices/{id}/approvals`: submit a durable 15-minute write approval request.
- `GET /api/v1/hardware/approvals`: list workspace approval records.
- `POST /api/v1/hardware/approvals/{approval_id}/decision`: approve/reject as a different workspace administrator.
- `POST /api/v1/hardware/approvals/{approval_id}/execute`: one-time execution by the approving administrator.

The dashboard includes inventory, health, capabilities, read operations and a two-person write-approval queue. Direct `POST /hardware/devices/{id}/operations` calls cannot self-approve writes; the legacy `approved=true` flag returns HTTP 409. To perform a physical write: (1) an authenticated operator or administrator submits `POST /hardware/devices/{id}/approvals`; (2) a different authenticated workspace administrator reviews it through `POST /hardware/approvals/{approval_id}/decision`; (3) only that approving administrator can explicitly execute it through `POST /hardware/approvals/{approval_id}/execute`. Requests expire after 15 minutes, can be executed only once, and requester/reviewer identities must differ. The request, review, execution result and failure status are persisted in the workspace database and audited. The per-device `settings.allow_writes=true` gate and driver-specific allow-lists remain mandatory. Credentials are rejected in approval payloads. This is an authenticated two-person workflow with durable audit records, not a cryptographic signature or certified safety interlock. Workspace boundaries apply to administrators too. Serial JSON commands additionally require an exact `command_allowlist` match; arbitrary firmware command strings are never passed through. The default is false. Modbus writes additionally require explicit `write_register_ranges` / `write_coil_ranges`; SCPI voltage/current setpoints require `scpi_max_voltage` / `scpi_max_current`, and `OUTP ON` separately requires `allow_output_enable=true`. OPC UA writes require an exact node allow-list; MQTT publish requires a topic prefix. Successful, denied and failed operations are audited.

## Bluetooth LE and CAN host setup

### Bluetooth LE GATT

Configure a known peripheral address/UUID; this driver deliberately does not scan, pair, or guess devices. Put the exact characteristic UUIDs in `read_characteristics` and `write_characteristics`. GATT writes need `allow_writes=true`, an explicit approved operation, and a characteristic in the write allow-list. Use the native Windows runtime with Windows Bluetooth enabled, or Linux with BlueZ running and the service account permitted to access the Bluetooth adapter. A Linux container additionally needs access to the host Bluetooth D-Bus socket; the default Compose deployment does not expose it. The peripheral's GATT profile and characteristic payload format remain vendor-specific.

Example settings:

```json
{"read_characteristics":["2A19"],"write_characteristics":["12345678-1234-1234-1234-123456789abc"],"allow_writes":false}
```

### CAN / USB-CAN

On Linux, configure a SocketCAN interface such as `can0` and bring it up using the host's documented CAN bitrate and termination settings. For Windows or other vendor adapters, install the manufacturer's driver and choose the matching python-can interface (for example `pcan`, `vector`, or `kvaser`) and channel. Add only approved transmit arbitration IDs to `tx_arbitration_ids`; all transmit calls require a completed two-person approval. Receive calls have a bounded timeout. The driver supports classic CAN frames up to 8 data bytes, not CAN-FD. Verify bus bitrate, termination, node IDs, and safe bench conditions before connecting to a live vehicle or industrial control network.

Example settings:

```json
{"interface":"socketcan","bitrate":500000,"tx_arbitration_ids":[291],"allow_writes":false}
```

## Vendor SDK extension

Use `examples/hardware/vendor_plugin_template.py` as a starting point. Package the vendor driver on the same host/worker and register an entry point:

```toml
[project.entry-points."nexora.hardware.drivers"]
acme_robot = "nexora_acme_driver:AcmeRobotDriver"
```

The factory must return an object implementing `health(device)`, `capabilities(device)` and `execute(device, operation, payload, approved)`. Plugins are trusted installed Python code and execute in the NEXORA process; only install reviewed vendor packages. A plugin must implement its own vendor-specific authentication, bounded input validation, command allow-lists, interlocks and explicit approval checks.

## Important physical integration boundary

The generic transports are implemented and tested with mocked devices. The optional `pro-av` domain adds OSC UDP, Art-Net ArtDMX, sACN E1.31 and MIDI output adapters. BLE requires an explicitly configured peripheral address and characteristic UUID allow-lists. CAN requires an explicitly configured host interface/channel and transmit arbitration-ID allow-list. Classic CAN payloads are limited to 8 bytes; CAN-FD is not enabled by this driver. They do not supply a universal register map or vendor command set. Before enabling writes, match the configuration and driver commands to the exact manufacturer/model/firmware manual, verify electrical and mechanical interlocks, and test on a safe isolated bench. Do not set `allow_writes=true` until the device-specific safety review is complete. A successful HTTP response is not proof of a safe or calibrated physical system.


## Live audio and lighting protocols

The optional `pro-av` hardware domain adds generic protocol transports for live production systems. These are protocol-level adapters, not manufacturer-specific control profiles.

### OSC over UDP

Configure a fixed destination and exact OSC path allow-list. OSC UDP has no standard acknowledgement, so a successful send reports that the packet was handed to the local network stack, not that the mixer or processor applied it.

```json
{
  "id": "foh-console-osc",
  "domain": "pro-av",
  "driver": "osc-udp",
  "endpoint": "udp://192.0.2.40:9000",
  "settings": {
    "allow_writes": false,
    "address_allowlist": ["/console/mute", "/console/fader"]
  }
}
```

Operation: `send`, payload example: `{"address":"/console/mute","args":[1,0]}`.

### Art-Net ArtDMX

Configure an explicit destination and universe allow-list. ArtDMX output is limited to classic 512-slot DMX universes, with even packet lengths as required by the protocol. Art-Net UDP has no delivery acknowledgement in this implementation.

```json
{
  "id": "stage-artnet-node",
  "domain": "pro-av",
  "driver": "artnet",
  "endpoint": "192.0.2.50",
  "settings": {
    "allow_writes": false,
    "universe_allowlist": [0, 1]
  }
}
```

Operation: `send_dmx`, payload example: `{"universe":1,"values":[0,255,0,0]}`.

### sACN E1.31 output

Configure a fixed IPv4 destination (commonly an E1.31 multicast address), a stable unique source CID UUID, and an explicit universe allow-list. Priority is bounded to 0–200 and DMX data to 512 slots. sACN UDP data packets have no delivery acknowledgement in this implementation.

```json
{
  "id": "stage-sacn-node",
  "domain": "pro-av",
  "driver": "sacn",
  "endpoint": "239.255.0.1",
  "settings": {
    "allow_writes": false,
    "source_cid": "12345678-1234-5678-1234-567812345678",
    "source_name": "NEXORA-X",
    "priority": 100,
    "universe_allowlist": [1, 2]
  }
}
```

Operation: `send_dmx`, payload example: `{"universe":1,"values":[0,255,0,0]}`.

### MIDI output

Configure the exact OS MIDI output port name. NEXORA-X does not auto-select a port. Only message types listed in `message_allowlist` can be sent.

```json
{
  "id": "lighting-midi-out",
  "domain": "pro-av",
  "driver": "midi",
  "endpoint": "USB MIDI Interface",
  "settings": {
    "allow_writes": false,
    "message_allowlist": ["control_change", "program_change"]
  }
}
```

Operation: `send`, payload example: `{"type":"control_change","channel":0,"control":7,"value":100}`.

Install the additional libraries through the existing `.[hardware]` extra. OSC, Art-Net, sACN and MIDI output all require device-side configuration and an administrator-approved write. UDP transports report `delivery_confirmed=false`; MIDI reports local port delivery only. No adapter claims that a remote console, fixture, or instrument applied a command unless the underlying protocol supplies an acknowledgement.


## Additional connectivity families

See [Universal Hardware Connectivity](UNIVERSAL_HARDWARE_CONNECTIVITY.md) for Wi-Fi/Ethernet TCP/UDP JSON, Bluetooth Classic RFCOMM, USB HID, UVC video capture (including HDMI-to-USB capture cards), and read-only audio-input metering. These adapters require explicit operator-supplied endpoints and device profiles. HDMI output/CEC/EDID and proprietary USB/Bluetooth profiles are not inferred from connector type.


## Runtime lifecycle, health supervision and safety interlocks

See [Hardware Runtime](HARDWARE_RUNTIME.md) for the transport-independent lifecycle
manager, bounded read-only health-probe retry policy, stale-health detection, and
vendor adapter API contract. The runtime never retries an operation after an
ambiguous transport failure: physical writes and motion commands are not assumed
to be idempotent. Existing authenticated two-person approval records remain the
authorization mechanism for physical writes. The optional `InterlockPolicy` adds
fail-closed checks for trusted emergency-stop, guard, deadman and similar safety
signals; it is not a certified safety controller and cannot replace hardware-rated
interlocks.

Vendor entry-point packages must now declare `API_VERSION = 1`, `VENDOR`, and
`MODEL_FAMILY`, and implement the three driver methods. The example at
`examples/hardware/vendor_plugin_template.py` demonstrates the versioned contract.
Plugins are trusted executable Python code; install reviewed, pinned packages on
dedicated hardware workers, not the public API process.
