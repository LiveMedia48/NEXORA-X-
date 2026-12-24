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
| `http-json` | HTTPS vendor/device gateways | Health, read and approved command API |\n| `ble-gatt` | Bluetooth Low Energy sensors and peripherals | Allow-listed GATT characteristic reads and approved writes; no scanning/pairing |\n| `can-bus` | CAN / SocketCAN / USB-CAN adapters | Bounded frame receive and allow-listed, approved classic-CAN transmit |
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

Copy `examples/hardware/devices.example.json` to a protected deployment file and set its JSON content as `NEXORA_HARDWARE_DEVICES`. The value is an array of device objects with unique IDs, one of the 14 domain names, a driver, operator-owned endpoint, timeout and optional settings. Set `workspace_id` to scope a device to one workspace; it defaults to `default`. Administrators can see all configured devices, while operators and viewers see only devices assigned to their workspace.

A minimal Modbus TCP entry:

```json
{"id":"plc-1","domain":"edge-iot","driver":"modbus-tcp","endpoint":"192.0.2.10","port":502,"unit_id":1,"enabled":true,"settings":{"allow_writes":false}}
```

For OPC UA, configure exact node IDs in `settings.node_allowlist`. For MQTT, configure a non-empty literal `topic_prefix`; topic matching is path-segment bounded (for example, `nexora/energy/` does not permit `nexora/energy-evil/`). Use `password_env: "MQTT_PASSWORD"` with `MQTT_PASSWORD` supplied by Vault or a mounted secret. For HTTPS device APIs, use `token_env: "NEXORA_DEVICE_API_TOKEN"`; never place a token in the JSON device configuration. The API token and MQTT password are supported by the Vault allow-list. For serial firmware, list exact command identifiers in `settings.command_allowlist`; the `command` operation rejects every command not on that list and still requires both `allow_writes=true` and per-request approval. Example: `"command_allowlist": ["set_led"]`. Example Modbus range syntax: `"write_register_ranges": [[100, 110]]`; example SCPI safety settings: `"scpi_max_voltage": 24, "scpi_max_current": 5, "allow_output_enable": false`.

## API and dashboard

- `GET /api/v1/hardware/devices`: list configured devices without connecting.
- `GET /api/v1/hardware/devices/{id}/capabilities`: list driver operations and restrictions.
- `POST /api/v1/hardware/devices/{id}/health`: make an explicit connection/health check.
- `POST /api/v1/hardware/devices/{id}/operations`: invoke one driver operation.

The dashboard includes inventory, health, capabilities and operation controls. All operation calls require an authenticated operator/admin. Every physical write also requires both server-side `settings.allow_writes=true` for that device and `approved=true` in the request. Serial JSON commands additionally require an exact `command_allowlist` match; arbitrary firmware command strings are never passed through. The default is false. Modbus writes additionally require explicit `write_register_ranges` / `write_coil_ranges`; SCPI voltage/current setpoints require `scpi_max_voltage` / `scpi_max_current`, and `OUTP ON` separately requires `allow_output_enable=true`. OPC UA writes require an exact node allow-list; MQTT publish requires a topic prefix. Successful, denied and failed operations are audited.

## Vendor SDK extension

Use `examples/hardware/vendor_plugin_template.py` as a starting point. Package the vendor driver on the same host/worker and register an entry point:

```toml
[project.entry-points."nexora.hardware.drivers"]
acme_robot = "nexora_acme_driver:AcmeRobotDriver"
```

The factory must return an object implementing `health(device)`, `capabilities(device)` and `execute(device, operation, payload, approved)`. Plugins are trusted installed Python code and execute in the NEXORA process; only install reviewed vendor packages. A plugin must implement its own vendor-specific authentication, bounded input validation, command allow-lists, interlocks and explicit approval checks.

## Important physical integration boundary

The generic transports are implemented and tested with mocked devices. BLE requires an explicitly configured peripheral address and characteristic UUID allow-lists. CAN requires an explicitly configured host interface/channel and transmit arbitration-ID allow-list. Classic CAN payloads are limited to 8 bytes; CAN-FD is not enabled by this driver. They do not supply a universal register map or vendor command set. Before enabling writes, match the configuration and driver commands to the exact manufacturer/model/firmware manual, verify electrical and mechanical interlocks, and test on a safe isolated bench. Do not set `allow_writes=true` until the device-specific safety review is complete. A successful HTTP response is not proof of a safe or calibrated physical system.
