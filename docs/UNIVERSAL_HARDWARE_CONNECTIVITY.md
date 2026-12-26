# Universal hardware connectivity layer

NEXORA-X selects a transport by the interface/protocol exposed by the equipment, not by guessing its brand. Configure a known endpoint and protocol from the manufacturer's manual or operating-system device list. No automatic network scan, Bluetooth pairing, USB enumeration, HDMI probing, or command transmission occurs at startup.

## Transport selection

| Physical connection / class | NEXORA-X driver | What it can do | Important boundary |
|---|---|---|---|
| Ethernet LAN / Wi-Fi IP device with newline JSON protocol | `tcp-json` | Bounded request/response commands over TCP | Device must implement the documented JSON framing and command identifiers |
| Ethernet LAN / Wi-Fi IP device with datagram protocol | `udp-json` | One-way JSON datagrams | UDP send is not proof of device receipt |
| Vendor HTTP/REST gateway over network | `http-json` | HTTPS JSON API | Vendor endpoint schema and authentication remain device-specific |
| Bluetooth Low Energy | `ble-gatt` | Allow-listed GATT reads/writes | Exact MAC/UUID and characteristic UUIDs required |
| Bluetooth Classic serial profile | `bluetooth-rfcomm` | RFCOMM JSON request/response | Requires RFCOMM support in the host OS and device firmware; not every Bluetooth device exposes SPP/RFCOMM |
| USB serial / UART / USB-to-RS232/RS485 | `serial-json` | Newline-delimited JSON over COM or /dev serial port | Firmware must implement the serial JSON contract |
| USB HID control device | `usb-hid` | Bounded HID report reads and approved writes | Requires VID:PID, report IDs and report format from the vendor |
| USB Ethernet adapter | `tcp-json`, `udp-json`, `http-json` | Same network drivers as wired LAN | USB adapter itself is an OS network interface, not a device command protocol |
| HDMI input through HDMI-to-USB capture card | `video-capture` | Read-only video metadata/frame probe through UVC | Capture card must expose a UVC camera device; direct HDMI output is not a generic command protocol |
| USB audio interface / sound card / line input | `audio-input` | Read-only short RMS level measurement | OS audio device index and explicit capture opt-in required; no audio playback |
| PLC / industrial Ethernet | `modbus-tcp`, `opcua`, `mqtt` | Standard industrial protocol operations | Register/node/topic allow-lists and two-person write approvals apply |
| Audio console / DSP / show control | `osc-udp`, `midi`, vendor plugin | Protocol-level control | Exact OSC paths/MIDI ports/vendor profile required |
| Lighting network | `artnet`, `sacn` | DMX universe output | Universe allow-list; UDP delivery cannot be confirmed |
| CAN / USB-CAN | `can-bus` | Classic CAN frames | Interface, bitrate, DBC and arbitration IDs required |
| Manufacturer-only SDK or proprietary bus | `plugin` | Vendor-specific adapter | Install a reviewed driver package implementing the plugin contract |

## Example device configuration

All entries are examples. Replace every endpoint, channel, VID/PID, UUID, device index and command with values verified for the actual equipment. Never copy example addresses as real device addresses.

```json
[
  {
    "id": "ethernet-controller",
    "domain": "edge-iot",
    "driver": "tcp-json",
    "endpoint": "192.0.2.40",
    "port": 9000,
    "settings": {
      "command_allowlist": ["status", "set_level"],
      "allow_writes": false
    }
  },
  {
    "id": "wifi-sensor",
    "domain": "edge-iot",
    "driver": "udp-json",
    "endpoint": "192.0.2.41",
    "port": 9001,
    "settings": {
      "command_allowlist": ["publish_reading"],
      "allow_writes": false
    }
  },
  {
    "id": "classic-bluetooth-controller",
    "domain": "edge-iot",
    "driver": "bluetooth-rfcomm",
    "endpoint": "AA:BB:CC:DD:EE:FF",
    "settings": {
      "channel": 1,
      "command_allowlist": ["status"],
      "allow_writes": false
    }
  },
  {
    "id": "usb-hid-panel",
    "domain": "pro-av",
    "driver": "usb-hid",
    "endpoint": "1234:ABCD",
    "settings": {
      "report_length": 64,
      "write_report_ids": [1],
      "allow_writes": false
    }
  },
  {
    "id": "hdmi-capture-card",
    "domain": "pro-av",
    "driver": "video-capture",
    "endpoint": "0",
    "settings": {
      "capture_enabled": false
    }
  },
  {
    "id": "usb-audio-interface-input",
    "domain": "pro-av",
    "driver": "audio-input",
    "endpoint": "2",
    "settings": {
      "capture_enabled": false,
      "channels": 2
    }
  }
]
```

## Install optional runtime dependencies

```powershell
python -m pip install -e ".[hardware]"
```

This installs optional drivers for serial, Modbus, MQTT, OPC UA, BLE, CAN, OSC, MIDI, USB HID, UVC video capture and audio input. Some OS drivers and native libraries (Bluetooth stack, PortAudio, USB permissions, capture-device driver) must also be installed by the operating system.

## Qualification and test stages

1. `nexora-hardware-qualify --json`: validate configuration and list capabilities without opening hardware.
2. `nexora-hardware-qualify --connect --json`: explicitly open supported read-only probes. It does not send commands or write outputs. Output-only UDP is marked unsupported.
3. CI protocol tests: fake sockets, fake devices, packet serialization, allow-lists, bounded payloads and approval gates.
4. Later hardware-in-the-loop test: connect the actual model using the vendor's protocol documentation and observe the physical response.

## HDMI and other non-command interfaces

HDMI carries digital audio/video, not a universal device-control command language. An HDMI-to-USB capture adapter that appears to the operating system as a UVC camera can be read using `video-capture`. HDMI display output, HDCP-protected capture, EDID management, CEC control, capture-card vendor controls and GPU display routing require different operating-system or manufacturer APIs; NEXORA-X must use a dedicated adapter for the specific feature and device. It must not treat an HDMI cable as a generic serial/network port.

Likewise, a connector shape does not identify the command protocol. USB can expose serial, HID, audio, video, storage or a proprietary interface. Ethernet/Wi-Fi may expose Modbus, OPC UA, MQTT, HTTP, TCP, UDP or a proprietary protocol. Bluetooth may expose BLE GATT, RFCOMM/SPP, HID or audio profiles. NEXORA-X requires an explicit protocol adapter for the function exposed by the device.

## Security boundary

- Endpoints are operator-configured; no broad network scan or auto-pairing.
- Commands require exact allow-lists and bounded JSON/report sizes.
- Physical writes still require `allow_writes=true` and the existing two-person approval workflow.
- Video/audio capture is disabled unless `capture_enabled=true` is explicitly configured.
- The audio adapter is input-only and does not play tones or route audio.
- Vendor plugins remain trusted in-process Python code; install only reviewed packages.
- A successful transport connection is not proof of device identity, calibration, safety or command compatibility.


## Local device discovery

Install the hardware extra, then run `nexora-hardware-discover --json`. The default report lists network interfaces, serial ports, USB HID devices and OS audio devices from local metadata. Use `--scan-bluetooth` only when you explicitly want a BLE advertisement scan; it does not pair or connect. Use `--probe-video` only when you explicitly want to open candidate UVC capture indices for identification; it reads no frames. No discovery mode sends device commands or writes.

Network and RFCOMM JSON transports may declare a `read_only_commands` subset inside `command_allowlist`. These commands may be requested without the two-person physical-write approval; every other request remains approval-gated and still requires `allow_writes=true`. The allow-list only authorizes command identifiers, not arbitrary shell or code execution.


## Remote client hardware agent (signed inventory and telemetry)

A client computer can run the restricted NEXORA-X agent. It submits local OS inventory only; it does not expose a remote shell, accept server commands, pair devices, or write to physical hardware. The server accepts reports only when their HMAC signature, timestamp window and one-time nonce are valid.

Configure server environment variable \`NEXORA_HARDWARE_AGENT_KEYS\` as a JSON object. Each key is an enrolled agent ID; each value contains a random secret of at least 32 characters and its target workspace:

\`\`\`json
{
  "studio-client-01": {
    "secret": "REPLACE_WITH_A_RANDOM_SECRET_OF_AT_LEAST_32_CHARACTERS",
    "workspace_id": "default"
  }
}
\`\`\`

Set the same agent ID and secret on the client. Keep the secret in an OS secret store or protected service environment; never commit it. Removing an agent entry revokes that agent.

Install and run on the client computer:

\`\`\`bash
python -m pip install -e ".[hardware]"
export NEXORA_SERVER_URL="https://your-nexora-server"
export NEXORA_HARDWARE_AGENT_ID="studio-client-01"
export NEXORA_HARDWARE_AGENT_SECRET="THE_SAME_RANDOM_SECRET"
export NEXORA_HARDWARE_HOST_ID="studio-client-01"
nexora-hardware-agent
\`\`\`

Use \`nexora-hardware-agent --interval 60\` for periodic inventory sync (minimum 30 seconds). HTTPS is required except for localhost. The client must already be able to reach the server over its private network/VPN; the agent does not create firewall openings.

A reviewed local vendor adapter can write telemetry samples to a UTF-8 JSON file and forward them with \`--telemetry-file telemetry.json\`:

\`\`\`json
[
  {
    "profile_id": "EXISTING_NEXORA_DEVICE_PROFILE_ID",
    "timestamp": "2026-12-26T18:00:00Z",
    "metrics": {"engine_temperature_c": 84.5, "engine_rpm": 1850}
  }
]
\`\`\`

Each profile must already exist in that workspace, and each metric must be declared readable in its capability descriptors before it appears on the adaptive dashboard. Timestamps are normalized to UTC. Samples older than 120 seconds are marked stale. A generic agent cannot infer JCB engine temperature, RPM, pressure or vehicle weight from a connector alone; the exact model, ECU/CAN/J1939/OBD protocol, signal definitions, vendor SDK and safe read-only adapter are required.

The signed ingestion endpoint is \`POST /api/v1/hardware-intelligence/agents/ingest\`. Read host snapshots with \`GET /api/v1/hardware-intelligence/agents/hosts\`; read profile samples with \`GET /api/v1/hardware-intelligence/devices/{profile_id}/telemetry\`. Agent credentials are restricted to this inventory/telemetry route and cannot authorize hardware controls, identity verification, catalog changes, server administration or another workspace.

Agent authentication uses a shared HMAC secret, a 60-second timestamp window and a unique nonce. Revoke compromised agents by removing their key. Production deployments should additionally provision per-agent certificates, managed rotation and independent endpoint integrity monitoring.


## SAE J1939 / CAN telemetry decoding

For a J1939-equipped vehicle or machine (including some construction equipment), NEXORA-X provides a read-only DBC decoding utility. It requires the actual machine's verified DBC file, CAN interface/channel and explicit signal allow-list. The DBC is not guessed or bundled.

Install the hardware extras, then run:

\`\`\`bash
nexora-hardware-j1939 --channel can0 --dbc ./vendor-machine.dbc --profile-id EXISTING_PROFILE_ID --signals EngineSpeed,EngineCoolantTemp --output telemetry.json
nexora-hardware-agent --telemetry-file telemetry.json
\`\`\`

Use the exact signal names from the supplied DBC. The decoder receives extended CAN frames only, decodes allow-listed numeric signals, bounds frame count and duration, and never transmits. Configure the CAN bitrate and interface in the operating system/vendor interface first. A DBC file is a decoding map, not proof that a signal is present, correctly scaled, safe, or applicable to the connected machine. Verify source, model year, ECU variant, signal scaling and operating conditions with the manufacturer before relying on values. J1939 PGNs and SPNs differ across OEMs and equipment variants; no generic engine temperature/RPM/weight values are assumed.
