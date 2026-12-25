# Hardware qualification and acceptance testing

NEXORA-X includes transport-level automated tests and a hardware qualification command.
The command is deliberately non-destructive:

```bash
pip install -e '.[hardware]'
nexora-hardware-qualify --json
```

The default command validates the operator-supplied `NEXORA_HARDWARE_DEVICES`
configuration, resolves each driver's declared capabilities, and produces a JSON
report. It does **not** open a socket, scan a network, open a serial port, connect
to Bluetooth, or send any command.

After the equipment, wiring, network route, vendor SDK and safety controls are
ready, an operator may explicitly request read-only connection probes:

```bash
nexora-hardware-qualify --connect --json
```

This calls only the driver's health method. It never invokes `execute_device`,
never sends OSC/Art-Net/sACN/MIDI output, never publishes MQTT messages, and
never performs a physical write. Output-only UDP protocols are marked
`not_supported` because a local UDP send cannot establish that a receiver got
or acted on the packet. A health probe passing is not proof of full device
compatibility, calibration, safety, or production readiness.

## Qualification stages

1. Configuration validation: unique device IDs, supported protocol, bounded
   timeouts, endpoint syntax, and protocol allow-lists.
2. Read-only transport probe: optional and explicitly enabled with `--connect`.
3. Protocol fixture tests: run in CI with fake transports and deterministic
   packets; no real equipment is required.
4. Hardware-in-the-loop acceptance: performed later against the exact model,
   firmware, interface, register map/node IDs, GATT characteristics, CAN DBC,
   SCPI command set, serial firmware contract or vendor SDK.
5. Safety sign-off: validate electrical/network isolation, emergency stop,
   interlocks, output limits and fail-safe behavior with the equipment owner.

## External equipment test matrix

| Driver | Automated local tests | Optional live probe | Later HIL acceptance |
|---|---|---|---|
| Modbus TCP | request validation, register bounds and fake-client behavior | TCP connection/read probe | register map, unit ID, safe read values |
| SCPI TCP | command allow-list and fake socket tests | TCP/SCPI identity or safe query | exact command dialect and instrument limits |
| MQTT | topic/payload validation and fake broker tests | broker connection | TLS/auth, topics, retained/QoS semantics |
| OPC UA | node allow-list and fake client tests | session connection | namespace/node IDs, certificates and security policy |
| Serial JSON | frame/command validation and fake serial tests | port open/read probe where supported | baud/framing/firmware protocol |
| HTTPS JSON | HTTPS and payload validation | authenticated health request | vendor schema, TLS trust and rate limits |
| BLE GATT | UUID and payload validation | adapter/device connection | service UUIDs, pairing and characteristic semantics |
| CAN bus | arbitration ID and frame validation | interface initialization | bitrate, DBC, termination and bus-off behavior |
| OSC UDP | address/argument and packet tests | not applicable | monitored receiver acknowledgement |
| Art-Net | ArtDMX packet/universe tests | not applicable | node discovery and DMX output observation |
| sACN E1.31 | PDU, universe and sequence tests | not applicable | receiver subscription and DMX output observation |
| MIDI | message validation and fake-port tests | output-port open | loopback/interface and receiver behavior |
| Vendor plugin | contract and approval-classification tests | plugin-defined health probe | vendor SDK version, license and physical interlocks |

## Report interpretation

- `passed`: the driver's read-only health probe returned reachable.
- `failed`: a configured health probe failed; inspect the sanitized error.
- `not_supported`: the protocol has no safe health probe in this implementation.
- `not_requested`: configuration was validated but no connection was attempted.

A passing software test or read-only probe must never be represented as proof
that physical equipment has been connected or accepted. All physical write
operations remain protected by the existing two-person approval workflow.
