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


## Bluetooth platform compatibility

Bluetooth LE uses the optional Bleak GATT backend. Its current maintainer-tested
platforms are Windows 11 build 22000 or later, Linux with BlueZ 5.55 or later,
and macOS 10.15 or later. macOS uses CoreBluetooth and its peripheral identifier
may be a host-specific UUID rather than a portable Bluetooth MAC address; use
the identifier returned by discovery on that Mac. Android support is backend and
runtime dependent and is not treated as a general desktop deployment target.

Bluetooth Classic RFCOMM is a separate profile and is not provided by Bleak.
NEXORA-X's socket transport checks whether the running Python/OS exposes
`AF_BLUETOOTH` and RFCOMM support. Linux deployments normally require BlueZ,
the Bluetooth service and appropriate adapter permissions. Windows and macOS
must be qualified on the exact Python build, OS Bluetooth stack and device profile;
if the native RFCOMM socket family is unavailable, install a reviewed platform or
manufacturer adapter rather than assuming BLE support implies RFCOMM support.
The RFCOMM channel must be known from the device's SPP/profile documentation.
No platform is considered hardware-qualified merely because the Python module
imports successfully.

References:
- Bleak supported platforms: https://bleak.readthedocs.io/en/stable/
- Python socket Bluetooth address/protocol forms: https://docs.python.org/3/library/socket.html
