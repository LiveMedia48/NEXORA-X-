# Hardware runtime lifecycle and vendor adapter contract

The hardware runtime is an explicit, transport-agnostic lifecycle layer. It wraps the
existing stateless drivers; it does not scan, pair, connect, or issue commands at
startup. Callers must explicitly request a read-only health probe before using a
runtime-managed operation.

## Lifecycle

- `DISABLED`: device configuration is disabled; no probe is attempted.
- `DISCONNECTED`: configured but not probed.
- `CONNECTING`: a bounded read-only health probe is in progress.
- `CONNECTED`: health probe confirmed reachability within the configured TTL.
- `DEGRADED`: health or operation failed; the runtime records a sanitized error.
- `BACKOFF`: a health probe is deferred until the bounded retry window.
- `CLOSED`: terminal state; the runtime cannot be reused.

`DeviceRuntime` uses a bounded retry policy for health probes only. It deliberately
does not retry operations: a dropped acknowledgement after a physical write is
ambiguous, and replaying a non-idempotent command could duplicate movement, output,
or power changes. Re-probe explicitly before retrying an operator-approved command.
The runtime is thread-safe and has no background polling thread. Applications can
schedule `probe()` at their own monitoring cadence and export `snapshot()` to
their telemetry system.

## Safety interlocks

`InterlockPolicy` is a fail-closed software guard. Every required condition must be
present and the value must be the literal boolean `true`; missing, false, null or
truthy non-boolean values fail the operation. The state mapping must be populated
by a trusted sensor/safety-controller integration, not by an untrusted API caller.
Example conditions include `emergency_stop_clear`, `guard_closed`, and
`deadman_active`.

This software check is not a certified safety controller, emergency-stop circuit,
safety PLC, or substitute for hardware-rated interlocks. Physical safety functions
must remain independent of NEXORA-X and be validated by the equipment owner.
Existing workspace-scoped two-person approval records remain mandatory for
physical writes; this runtime guard is an additional condition, not a replacement.

## Manufacturer adapter API

Reviewed vendor packages can register adapters explicitly through
`VendorAdapterRegistry`. Each adapter must declare:

- `API_VERSION = 1`
- `VENDOR`: manufacturer name
- `MODEL_FAMILY`: supported model family or product range
- `health(device)`: bounded, read-only reachability/identity probe
- `capabilities(device)`: declared operations and model-specific limits
- `execute(device, operation, payload, approved)`: validated vendor command

Use the existing `nexora.hardware.drivers` Python entry-point group for packaged
drivers. Vendor plugins are executable trusted code; review source, pin versions,
verify signatures through the deployment's package policy, and install only on
dedicated hardware workers. Never load an unknown vendor wheel into the main API
process. Each adapter must map exact model/firmware command sets, register maps,
GATT UUIDs, CAN DBC definitions, safety limits, authentication and idempotency
semantics. A generic connector cannot infer these from USB, Bluetooth, Ethernet or
a model name alone.

## Validation

Run the hardware test suite without physical devices:

```bash
python -m pytest tests/test_hardware_drivers.py tests/test_hardware_discovery.py tests/test_hardware_qualification.py tests/test_hardware_runtime.py
```

These tests use fake drivers and protocol fixtures. They do not prove that any
physical hardware has been connected or qualified.

## Fleet inventory and health monitoring

`HardwareFleetRuntime` accepts a bounded set of already validated `DeviceConfig` objects and builds metadata-only runtime entries. `inventory()` does not connect. An operator or scheduler explicitly calls `probe(device_id)` or `probe_all()`; each device is isolated so one failed probe does not stop checks for other devices. The returned snapshots expose lifecycle state, last successful check, consecutive failures and next-probe time. `remove()` closes one runtime; `close()` closes all runtime sessions. The coordinator starts no background thread and never performs an automatic network scan.
