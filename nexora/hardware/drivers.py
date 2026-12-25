"""Operator-configured physical-device transports.

No discovery scans or device commands occur at import/startup. Device endpoints and
allow-lists come only from NEXORA_HARDWARE_DEVICES (operator-controlled config).
"""
from __future__ import annotations

import importlib.metadata
import json
import math
import os
import re
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

from nexora.config import settings

DOMAINS = frozenset({
    "ai", "agents", "robotics", "quantum", "cybersecurity", "biotech",
    "spatial", "digital-twins", "bci", "edge-iot", "nanotechnology",
    "energy", "space", "advanced-computing", "pro-av",
})
DRIVERS = frozenset({"modbus-tcp", "mqtt", "opcua", "scpi-tcp", "serial-json", "http-json", "ble-gatt", "can-bus", "osc-udp", "artnet", "sacn", "midi", "plugin", "tcp-json", "udp-json", "bluetooth-rfcomm", "usb-hid", "video-capture", "audio-input"})
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_NODE = re.compile(r"^[A-Za-z0-9_:/;.= -]{1,240}$")
_SCPI_SAFE = frozenset({"*IDN?", "*OPC?", "*STB?", "SYST:ERR?", "MEAS:VOLT?", "MEAS:CURR?", "MEAS:POW?", "OUTP?", "SYST:VERS?"})
_SCPI_WRITE = re.compile(r"^(?:OUTP (?:ON|OFF)|VOLT(?:age)? [0-9]{1,5}(?:\.[0-9]{1,4})?|CURR(?:ent)? [0-9]{1,5}(?:\.[0-9]{1,4})?)$", re.I)


class HardwareError(RuntimeError):
    """Safe, sanitized device error."""


@dataclass(frozen=True)
class DeviceConfig:
    device_id: str
    domain: str
    driver: str
    endpoint: str
    port: int | None = None
    timeout_seconds: float = 3.0
    unit_id: int = 1
    enabled: bool = True
    workspace_id: str = "default"
    settings: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: Any) -> "DeviceConfig":
        if not isinstance(raw, dict):
            raise ValueError("Each hardware device must be an object")
        device_id, domain, driver, endpoint = (raw.get(k) for k in ("id", "domain", "driver", "endpoint"))
        if not isinstance(device_id, str) or not _ID.fullmatch(device_id):
            raise ValueError("Hardware device id is invalid")
        if (not isinstance(domain, str) or domain not in DOMAINS
                or not isinstance(driver, str) or driver not in DRIVERS):
            raise ValueError("Hardware domain or driver is unsupported")
        if not isinstance(endpoint, str) or not endpoint or len(endpoint) > 512:
            raise ValueError("Hardware endpoint is required")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be boolean")
        workspace_id = raw.get("workspace_id", "default")
        if not isinstance(workspace_id, str) or not _ID.fullmatch(workspace_id):
            raise ValueError("Hardware workspace_id is invalid")
        port = raw.get("port")
        if port is not None and (not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535):
            raise ValueError("Hardware port must be between 1 and 65535")
        timeout = raw.get("timeout_seconds", 3.0)
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0.2 <= timeout <= 15:
            raise ValueError("Hardware timeout must be between 0.2 and 15 seconds")
        unit = raw.get("unit_id", 1)
        if not isinstance(unit, int) or isinstance(unit, bool) or not 0 <= unit <= 247:
            raise ValueError("Modbus unit_id must be between 0 and 247")
        options = raw.get("settings", {})
        if not isinstance(options, dict) or len(json.dumps(options)) > 8192:
            raise ValueError("Hardware settings must be a small JSON object")
        if "allow_writes" in options and not isinstance(options["allow_writes"], bool):
            raise ValueError("allow_writes must be boolean and defaults to false")
        if "allow_output_enable" in options and not isinstance(options["allow_output_enable"], bool):
            raise ValueError("allow_output_enable must be boolean and defaults to false")
        command_allowlist = options.get("command_allowlist", [])
        if (not isinstance(command_allowlist, list) or len(command_allowlist) > 64
                or any(not isinstance(command, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,47}", command)
                       for command in command_allowlist)
                or len(command_allowlist) != len(set(command_allowlist))):
            raise ValueError("command_allowlist must contain at most 64 unique safe command identifiers")
        for range_key in ("write_register_ranges", "write_coil_ranges"):
            ranges=options.get(range_key, [])
            if not isinstance(ranges,list) or len(ranges)>128:
                raise ValueError(f"{range_key} must be a list of at most 128 address ranges")
            for address_range in ranges:
                if (not isinstance(address_range,list) or len(address_range)!=2
                    or any(not isinstance(v,int) or isinstance(v,bool) for v in address_range)
                    or not 0<=address_range[0]<=address_range[1]<=65535):
                    raise ValueError(f"{range_key} entries must be [start,end] within 0..65535")
        for limit_key in ("scpi_max_voltage", "scpi_max_current"):
            if limit_key in options and (not isinstance(options[limit_key],(int,float))
                    or isinstance(options[limit_key],bool) or not math.isfinite(options[limit_key])
                    or options[limit_key]<=0):
                raise ValueError(f"{limit_key} must be a positive finite number")
        if driver in {"modbus-tcp", "scpi-tcp"}:
            parsed = urlparse("tcp://" + endpoint if "://" not in endpoint else endpoint)
            if parsed.scheme != "tcp" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/"):
                raise ValueError("TCP hardware endpoint must be a host name or IP address")
            if port is None:
                port = parsed.port
            if port is None:
                raise ValueError("TCP hardware port is required")
            endpoint = parsed.hostname
        if driver == "serial-json":
            if not endpoint.startswith(("/dev/", "COM")):
                raise ValueError("Serial endpoint must be an explicit /dev path or COM port")
            baud = options.get("baudrate", 115200)
            if not isinstance(baud, int) or isinstance(baud, bool) or not 300 <= baud <= 4_000_000:
                raise ValueError("Serial baudrate must be between 300 and 4000000")
        if driver == "mqtt":
            parsed = urlparse(endpoint)
            if parsed.scheme not in {"mqtt", "mqtts"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/"):
                raise ValueError("MQTT endpoint must use mqtt:// or mqtts:// without embedded credentials or paths")
            prefix = options.get("topic_prefix")
            if options.get("username") and not options.get("password_env"):
                raise ValueError("MQTT password_env is required when username authentication is configured")
            if not isinstance(prefix, str) or not prefix or len(prefix) > 200 or "+" in prefix or "#" in prefix:
                raise ValueError("MQTT requires a non-empty, literal topic_prefix allow-list")
        if driver == "opcua":
            parsed = urlparse(endpoint)
            if parsed.scheme != "opc.tcp" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("OPC UA endpoint must use opc.tcp:// without embedded credentials")
            nodes = options.get("node_allowlist", [])
            if not isinstance(nodes, list) or len(nodes) > 512 or any(not isinstance(n, str) or not _NODE.fullmatch(n) for n in nodes):
                raise ValueError("OPC UA node_allowlist must contain at most 512 valid node IDs")
        if driver == "http-json":
            parsed = urlparse(endpoint)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("Hardware HTTP endpoint must be HTTPS without embedded credentials")
        if driver == "ble-gatt":
            if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}|[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}", endpoint):
                raise ValueError("BLE endpoint must be an explicit Bluetooth MAC address or device UUID")
            for key in ("read_characteristics", "write_characteristics"):
                values = options.get(key, [])
                if (not isinstance(values, list) or len(values) > 128
                        or any(not isinstance(value, str) or not re.fullmatch(
                            r"(?:[0-9A-Fa-f]{4}|[0-9A-Fa-f]{8}|[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})", value)
                            for value in values)):
                    raise ValueError(f"{key} must contain at most 128 valid GATT UUIDs")
        if driver == "osc-udp":
            parsed = urlparse(endpoint)
            if (parsed.scheme != "udp" or not parsed.hostname or not parsed.port
                    or parsed.username or parsed.password or parsed.path not in ("", "/")
                    or parsed.query or parsed.fragment):
                raise ValueError("OSC endpoint must be udp://host:port without credentials or paths")
            if port is not None and port != parsed.port:
                raise ValueError("OSC endpoint port and port field must match")
            port = parsed.port
            endpoint = parsed.hostname
            addresses = options.get("address_allowlist", [])
            if (not isinstance(addresses, list) or not 1 <= len(addresses) <= 128
                    or any(not isinstance(value, str) or not re.fullmatch(r"/[A-Za-z0-9_./-]{1,127}", value)
                           for value in addresses)
                    or len(addresses) != len(set(addresses))):
                raise ValueError("OSC address_allowlist must contain 1 to 128 unique OSC paths")
        if driver == "artnet":
            parsed = urlparse("udp://" + endpoint if "://" not in endpoint else endpoint)
            if (parsed.scheme != "udp" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
                raise ValueError("Art-Net endpoint must be a host or UDP URL without credentials or paths")
            if parsed.port is not None and port is not None and parsed.port != port:
                raise ValueError("Art-Net endpoint port and port field must match")
            port = port or parsed.port or 6454
            if not 1 <= port <= 65535:
                raise ValueError("Art-Net UDP port is invalid")
            universes = options.get("universe_allowlist", [])
            if (not isinstance(universes, list) or not 1 <= len(universes) <= 128
                    or any(not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 32767
                           for value in universes)
                    or len(universes) != len(set(universes))):
                raise ValueError("Art-Net universe_allowlist must contain 1 to 128 unique universes")
            endpoint = parsed.hostname
        if driver == "sacn":
            parsed = urlparse("udp://" + endpoint if "://" not in endpoint else endpoint)
            if (parsed.scheme != "udp" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
                raise ValueError("sACN endpoint must be a UDP IPv4 host without credentials or paths")
            try:
                import ipaddress
                ipaddress.IPv4Address(parsed.hostname)
                uuid.UUID(str(options.get("source_cid", "")))
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError("sACN requires an IPv4 destination and a valid source_cid UUID") from exc
            if parsed.port is not None and port is not None and parsed.port != port:
                raise ValueError("sACN endpoint port and port field must match")
            port = port or parsed.port or 5568
            source_name = options.get("source_name", "NEXORA-X")
            if not isinstance(source_name, str) or not source_name.strip() or len(source_name.encode("utf-8")) > 63:
                raise ValueError("sACN source_name must contain 1 to 63 UTF-8 bytes")
            priority = options.get("priority", 100)
            if not isinstance(priority, int) or isinstance(priority, bool) or not 0 <= priority <= 200:
                raise ValueError("sACN priority must be between 0 and 200")
            universes = options.get("universe_allowlist", [])
            if (not isinstance(universes, list) or not 1 <= len(universes) <= 128
                    or any(not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 63999
                           for value in universes)
                    or len(universes) != len(set(universes))):
                raise ValueError("sACN universe_allowlist must contain 1 to 128 unique universes from 1 to 63999")
            endpoint = parsed.hostname
        if driver == "midi":
            if not endpoint.strip() or len(endpoint) > 128 or any(ord(ch) < 32 for ch in endpoint):
                raise ValueError("MIDI endpoint must be an exact configured output port name")
            allowed_messages = options.get("message_allowlist", ["note_on", "note_off", "control_change", "program_change"])
            valid_messages = {"note_on", "note_off", "control_change", "program_change", "pitchwheel", "clock", "start", "stop"}
            if (not isinstance(allowed_messages, list) or not 1 <= len(allowed_messages) <= len(valid_messages)
                    or any(value not in valid_messages for value in allowed_messages)
                    or len(allowed_messages) != len(set(allowed_messages))):
                raise ValueError("MIDI message_allowlist contains unsupported or duplicate message types")
        if driver in {"tcp-json", "udp-json"}:
            scheme = "tcp" if driver == "tcp-json" else "udp"
            parsed = urlparse((scheme + "://") + endpoint if "://" not in endpoint else endpoint)
            if (parsed.scheme != scheme or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
                raise ValueError(f"{driver} endpoint must be a {scheme} host or URL")
            if port is not None and parsed.port is not None and port != parsed.port:
                raise ValueError("Endpoint port and port field must match")
            port = port or parsed.port
            if port is None:
                raise ValueError(f"{driver} requires an explicit port")
            endpoint = parsed.hostname
            commands = options.get("command_allowlist", [])
            if (not isinstance(commands, list) or not 1 <= len(commands) <= 64
                    or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,47}", x) for x in commands)
                    or len(commands) != len(set(commands))):
                raise ValueError("Network command_allowlist must contain 1 to 64 unique identifiers")
            read_only = options.get("read_only_commands", [])
            if (not isinstance(read_only, list) or len(read_only) > 64
                    or any(command not in commands for command in read_only)
                    or len(read_only) != len(set(read_only))):
                raise ValueError("read_only_commands must be a unique subset of command_allowlist")
        if driver == "bluetooth-rfcomm":
            if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", endpoint):
                raise ValueError("Bluetooth RFCOMM endpoint must be an explicit MAC address")
            channel = options.get("channel", port or 1)
            if not isinstance(channel, int) or isinstance(channel, bool) or not 1 <= channel <= 30:
                raise ValueError("Bluetooth RFCOMM channel must be between 1 and 30")
            port = channel
            commands = options.get("command_allowlist", [])
            if (not isinstance(commands, list) or not 1 <= len(commands) <= 64
                    or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,47}", x) for x in commands)):
                raise ValueError("Bluetooth RFCOMM command_allowlist must contain 1 to 64 identifiers")
            read_only = options.get("read_only_commands", [])
            if (not isinstance(read_only, list) or len(read_only) > 64
                    or any(command not in commands for command in read_only)
                    or len(read_only) != len(set(read_only))):
                raise ValueError("read_only_commands must be a unique subset of command_allowlist")
        if driver == "usb-hid":
            if not re.fullmatch(r"[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4}", endpoint):
                raise ValueError("USB HID endpoint must be an explicit vendor_id:product_id pair")
            report_length = options.get("report_length", 64)
            if not isinstance(report_length, int) or isinstance(report_length, bool) or not 1 <= report_length <= 64:
                raise ValueError("USB HID report_length must be between 1 and 64 bytes")
            report_ids = options.get("write_report_ids", [])
            if (not isinstance(report_ids, list) or len(report_ids) > 32
                    or any(not isinstance(x, int) or isinstance(x, bool) or not 1 <= x <= 255 for x in report_ids)
                    or len(report_ids) != len(set(report_ids))):
                raise ValueError("USB HID write_report_ids must contain unique report IDs from 1 to 255")
        if driver == "video-capture":
            if not endpoint or len(endpoint) > 256 or any(ord(ch) < 32 for ch in endpoint):
                raise ValueError("Video capture endpoint must be an OS device index or explicit path")
            if "capture_enabled" in options and not isinstance(options["capture_enabled"], bool):
                raise ValueError("capture_enabled must be boolean")
        if driver == "audio-input":
            if not endpoint.isdigit():
                raise ValueError("Audio input endpoint must be an explicit sound-device index")
            if "capture_enabled" in options and not isinstance(options["capture_enabled"], bool):
                raise ValueError("capture_enabled must be boolean")
            channels = options.get("channels", 1)
            if not isinstance(channels, int) or isinstance(channels, bool) or not 1 <= channels <= 2:
                raise ValueError("Audio input channels must be 1 or 2")
        if driver == "can-bus":
            interface = options.get("interface", "socketcan")
            if not isinstance(interface, str) or interface not in {"socketcan", "pcan", "vector", "kvaser", "slcan", "virtual", "gs_usb", "usb2can"}:
                raise ValueError("CAN interface is unsupported")
            bitrate = options.get("bitrate", 500000)
            if not isinstance(bitrate, int) or isinstance(bitrate, bool) or not 10000 <= bitrate <= 1000000:
                raise ValueError("CAN bitrate must be between 10000 and 1000000")
            ids = options.get("tx_arbitration_ids", [])
            if (not isinstance(ids, list) or len(ids) > 256
                    or any(not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 0x1FFFFFFF for value in ids)
                    or len(ids) != len(set(ids))):
                raise ValueError("tx_arbitration_ids must contain at most 256 unique CAN arbitration IDs")
        return cls(device_id=device_id, domain=domain, driver=driver, endpoint=endpoint,
                   port=port, timeout_seconds=float(timeout), unit_id=unit,
                   enabled=enabled, workspace_id=workspace_id, settings=dict(options))


class DeviceDriver(Protocol):
    def health(self, device: DeviceConfig) -> dict[str, Any]: ...
    def capabilities(self, device: DeviceConfig) -> dict[str, Any]: ...
    def execute(self, device: DeviceConfig, operation: str, payload: dict[str, Any], approved: bool) -> dict[str, Any]: ...


def _bounded_int(value: Any, name: str, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _bounded_values(value: Any, max_count: int = 125) -> list[int]:
    if not isinstance(value, list) or not 1 <= len(value) <= max_count:
        raise ValueError(f"values must contain 1 to {max_count} integers")
    return [_bounded_int(item, "register value", 0, 65535) for item in value]


def _approved(approved: bool, device: DeviceConfig) -> None:
    if device.settings.get("allow_writes") is not True:
        raise PermissionError("Physical device writes are disabled in device configuration")
    if not approved:
        raise PermissionError("Physical device writes require explicit operator approval")


def _address_allowed(device: DeviceConfig, range_key: str, address: int, count: int) -> None:
    ranges=device.settings.get(range_key, [])
    end=address+count-1
    if not any(start<=address and end<=stop for start,stop in ranges):
        raise PermissionError(f"Physical write is outside configured {range_key}")


class ModbusTcpDriver:
    def _client(self, d: DeviceConfig):
        try:
            from pymodbus.client import ModbusTcpClient
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: modbus") from exc
        return ModbusTcpClient(d.endpoint, port=d.port, timeout=d.timeout_seconds)

    def health(self, d):
        client = self._client(d)
        try:
            ok = client.connect()
            return {"reachable": bool(ok), "protocol": "Modbus TCP"}
        finally:
            client.close()

    def capabilities(self, d):
        return {"protocol": "Modbus TCP", "operations": ["read_holding", "read_input", "read_coils", "write_registers", "write_coil"], "unit_id": d.unit_id}

    def execute(self, d, operation, payload, approved):
        if operation not in self.capabilities(d)["operations"]:
            raise ValueError("Unsupported Modbus operation")
        address = _bounded_int(payload.get("address"), "address", 0, 65535)
        count = None
        values = None
        coil_value = None
        if operation in {"read_holding", "read_input", "read_coils"}:
            count = _bounded_int(payload.get("count", 1), "count", 1, 125 if operation != "read_coils" else 2000)
        elif operation == "write_registers":
            _approved(approved, d)
            values = _bounded_values(payload.get("values"))
            _address_allowed(d, "write_register_ranges", address, len(values))
        else:
            _approved(approved, d)
            coil_value = payload.get("value")
            if not isinstance(coil_value, bool):
                raise ValueError("coil value must be boolean")
            _address_allowed(d, "write_coil_ranges", address, 1)
        client = self._client(d)
        try:
            if not client.connect():
                raise HardwareError("Modbus TCP device is unreachable")
            kwargs = {"device_id": d.unit_id}
            if operation in {"read_holding", "read_input", "read_coils"}:
                method = {"read_holding": client.read_holding_registers, "read_input": client.read_input_registers, "read_coils": client.read_coils}[operation]
                result = method(address, count=count, **kwargs)
            elif operation == "write_registers":
                result = client.write_registers(address, values, **kwargs)
            else:
                result = client.write_coil(address, coil_value, **kwargs)
            if result.isError():
                raise HardwareError("Modbus device returned an error response")
            data = getattr(result, "registers", getattr(result, "bits", None))
            return {"protocol": "Modbus TCP", "operation": operation, "address": address, "data": data}
        finally:
            client.close()


class ScpiTcpDriver:
    def _exchange(self, d: DeviceConfig, command: str) -> str:
        with socket.create_connection((d.endpoint, int(d.port)), timeout=d.timeout_seconds) as sock:
            sock.settimeout(d.timeout_seconds)
            sock.sendall((command + "\n").encode("ascii"))
            data = bytearray()
            while len(data) < 4096:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data.extend(chunk)
                if b"\n" in chunk:
                    break
            return data.decode("ascii", errors="strict").strip()

    def health(self, d):
        return {"reachable": bool(self._exchange(d, "*IDN?")), "protocol": "SCPI over TCP"}
    def capabilities(self, d):
        return {"protocol": "SCPI over TCP", "operations": ["scpi"], "query_allowlist": sorted(_SCPI_SAFE), "write_pattern": "OUTP ON/OFF, VOLT, CURR (two-person approval required)"}
    def execute(self, d, operation, payload, approved):
        if operation != "scpi":
            raise ValueError("SCPI driver supports only scpi operation")
        command = payload.get("command")
        if not isinstance(command, str) or len(command) > 80 or any(ord(ch) < 32 for ch in command):
            raise ValueError("SCPI command is invalid")
        command = command.strip().upper()
        if command not in _SCPI_SAFE:
            if not _SCPI_WRITE.fullmatch(command):
                raise ValueError("SCPI command is not allow-listed")
            _approved(approved, d)
            if command == "OUTP ON" and d.settings.get("allow_output_enable") is not True:
                raise PermissionError("SCPI output enable is disabled in device configuration")
            if command.startswith("VOLT"):
                match=re.search(r" ([0-9]+(?:\.[0-9]+)?)$",command)
                limit=d.settings.get("scpi_max_voltage")
                if not match or limit is None or float(match.group(1))>float(limit):
                    raise PermissionError("SCPI voltage command exceeds or lacks configured scpi_max_voltage")
            if command.startswith("CURR"):
                match=re.search(r" ([0-9]+(?:\.[0-9]+)?)$",command)
                limit=d.settings.get("scpi_max_current")
                if not match or limit is None or float(match.group(1))>float(limit):
                    raise PermissionError("SCPI current command exceeds or lacks configured scpi_max_current")
        return {"protocol": "SCPI over TCP", "command": command, "response": self._exchange(d, command)}


class SerialJsonDriver:
    def _exchange(self, d: DeviceConfig, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            import serial
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: serial") from exc
        with serial.Serial(d.endpoint, baudrate=int(d.settings.get("baudrate", 115200)),
                           timeout=d.timeout_seconds, write_timeout=d.timeout_seconds) as port:
            port.write((json.dumps(payload, separators=(",", ":")) + "\n").encode())
            line = port.readline(8193)
        if not line or len(line) > 8192:
            raise HardwareError("Serial device did not return a bounded response")
        try:
            response = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HardwareError("Serial device returned invalid JSON") from exc
        if not isinstance(response, dict):
            raise HardwareError("Serial device response must be a JSON object")
        return response
    def health(self, d):
        return {"reachable": self._exchange(d, {"op": "health"}).get("ok") is True, "protocol": "serial newline-delimited JSON"}
    def capabilities(self, d):
        return {"protocol": "serial newline-delimited JSON", "operations": ["health", "capabilities", "read", "command"], "device_contract": "JSON line request/response; vendor firmware must implement this contract"}
    def execute(self, d, operation, payload, approved):
        if operation not in {"health", "capabilities", "read", "command"}:
            raise ValueError("Unsupported serial operation")
        if operation == "command":
            _approved(approved, d)
            command = payload.get("command")
            allowed_commands = d.settings.get("command_allowlist", [])
            if not isinstance(command, str) or command not in allowed_commands:
                raise PermissionError("Serial command is not in the configured command_allowlist")
        if len(json.dumps(payload)) > 4096:
            raise ValueError("Serial payload is too large")
        return self._exchange(d, {"op": operation, "payload": payload})


class MqttDriver:
    def _client(self, d):
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: mqtt") from exc
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        username = d.settings.get("username")
        password_env = d.settings.get("password_env")
        if username:
            secret = settings.mqtt_password if password_env == "MQTT_PASSWORD" else None
            password = secret.get_secret_value() if secret else (os.getenv(str(password_env), "") if password_env else "")
            client.username_pw_set(username, password)
        if d.endpoint.startswith("mqtts://"):
            client.tls_set()
        return client
    def _connect(self, d):
        parsed = urlparse(d.endpoint)
        if parsed.scheme not in {"mqtt", "mqtts"} or not parsed.hostname:
            raise ValueError("MQTT endpoint must use mqtt:// or mqtts://")
        client = self._client(d)
        client.connect(parsed.hostname, parsed.port or (8883 if parsed.scheme == "mqtts" else 1883), int(d.timeout_seconds))
        client.loop_start()
        deadline=time.monotonic()+d.timeout_seconds
        while not client.is_connected() and time.monotonic()<deadline:
            time.sleep(0.02)
        if not client.is_connected():
            client.loop_stop()
            client.disconnect()
            raise HardwareError("MQTT broker did not complete the connection handshake")
        return client
    def health(self, d):
        client = self._connect(d)
        try: return {"reachable": client.is_connected(), "protocol": "MQTT"}
        finally: client.loop_stop(); client.disconnect()
    def capabilities(self, d):
        return {"protocol": "MQTT", "operations": ["publish"], "topic_prefix": d.settings.get("topic_prefix", "")}
    def execute(self, d, operation, payload, approved):
        if operation != "publish": raise ValueError("MQTT driver supports publish only")
        _approved(approved, d)
        topic, body = payload.get("topic"), payload.get("message")
        prefix = str(d.settings.get("topic_prefix", "")).rstrip("/")
        if (not isinstance(topic, str) or not prefix
                or not (topic == prefix or topic.startswith(prefix + "/"))
                or len(topic) > 256 or "+" in topic or "#" in topic
                or any(not part for part in topic.split("/"))):
            raise ValueError("MQTT topic must be within a complete path segment of the configured topic prefix")
        if not isinstance(body, dict) or len(json.dumps(body)) > 8192:
            raise ValueError("MQTT message must be a bounded JSON object")
        client = self._connect(d)
        try:
            info = client.publish(topic, json.dumps(body), qos=1, retain=False)
            info.wait_for_publish(timeout=d.timeout_seconds)
            if not info.is_published(): raise HardwareError("MQTT publish was not acknowledged")
            return {"protocol": "MQTT", "topic": topic, "published": True}
        finally: client.loop_stop(); client.disconnect()


class OpcUaDriver:
    def _client(self, d):
        try:
            from asyncua.sync import Client
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: opcua") from exc
        return Client(d.endpoint, timeout=d.timeout_seconds)
    def health(self, d):
        client=self._client(d)
        try:
            client.connect()
            return {"reachable": True, "protocol": "OPC UA"}
        finally:
            try: client.disconnect()
            except Exception: pass
    def capabilities(self, d):
        return {"protocol":"OPC UA","operations":["read","write"],"node_allowlist":d.settings.get("node_allowlist",[])}
    def execute(self,d,operation,payload,approved):
        if operation not in {"read","write"}: raise ValueError("Unsupported OPC UA operation")
        node_id=payload.get("node_id")
        allowed=d.settings.get("node_allowlist",[])
        if not isinstance(node_id,str) or node_id not in allowed or not _NODE.fullmatch(node_id):
            raise PermissionError("OPC UA node is not in the configured allow-list")
        if operation=="write":
            _approved(approved, d)
        client=self._client(d)
        try:
            client.connect()
            node=client.get_node(node_id)
            if operation=="read": value=node.read_value()
            else:
                value=payload.get("value")
                if not isinstance(value,(str,int,float,bool)) or isinstance(value,float) and not math.isfinite(value):
                    raise ValueError("OPC UA write value must be a finite scalar")
                node.write_value(value)
            return {"protocol":"OPC UA","operation":operation,"node_id":node_id,"value":value}
        finally:
            try: client.disconnect()
            except Exception: pass


class HttpJsonDriver:
    def health(self,d):
        return self.execute(d,"health",{},False)
    def capabilities(self,d):
        return {"protocol":"HTTPS JSON device API","operations":["health","read","command"]}
    def execute(self,d,operation,payload,approved):
        import httpx
        if operation not in {"health","read","command"}: raise ValueError("Unsupported HTTP device operation")
        if operation=="command": _approved(approved, d)
        token_env=d.settings.get("token_env")
        secret=settings.device_api_token if token_env == "NEXORA_DEVICE_API_TOKEN" else None
        token=secret.get_secret_value() if secret else (os.getenv(str(token_env),"") if token_env else "")
        if not token: raise HardwareError("HTTP device API token is not configured")
        with httpx.Client(timeout=d.timeout_seconds,verify=True,follow_redirects=False,trust_env=False) as client:
            response=client.post(d.endpoint.rstrip("/")+"/v1/"+operation,json=payload,
                                 headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
        if not 200<=response.status_code<300: raise HardwareError(f"HTTP device API returned {response.status_code}")
        data=response.json()
        if not isinstance(data,dict): raise HardwareError("HTTP device response must be a JSON object")
        return {"protocol":"HTTPS JSON device API","operation":operation,"result":data}


class BleGattDriver:
    """Bounded Bluetooth LE GATT access; no pairing or scanning is performed."""

    def _run(self, device: DeviceConfig, operation: str, characteristic: str | None = None,
             value: bytes | None = None) -> Any:
        import asyncio
        try:
            from bleak import BleakClient
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: bleak") from exc

        async def call():
            async with BleakClient(device.endpoint, timeout=device.timeout_seconds) as client:
                if not client.is_connected:
                    raise HardwareError("BLE peripheral is not connected")
                if operation == "health":
                    return {"reachable": True, "protocol": "Bluetooth LE GATT"}
                if operation == "read":
                    return bytes(await client.read_gatt_char(characteristic)).hex()
                await client.write_gatt_char(characteristic, value, response=True)
                return {"written": True, "bytes": len(value or b"")}
        try:
            return asyncio.run(call())
        except HardwareError:
            raise
        except Exception as exc:
            raise HardwareError("Bluetooth LE GATT operation failed") from exc

    def health(self, d):
        return {"reachable": bool(self._run(d, "health")), "protocol": "Bluetooth LE GATT"}

    def capabilities(self, d):
        return {"protocol": "Bluetooth LE GATT", "operations": ["read", "write"],
                "read_characteristics": d.settings.get("read_characteristics", []),
                "write_characteristics": d.settings.get("write_characteristics", []),
                "pairing_or_scanning": False}

    def execute(self, d, operation, payload, approved):
        if operation not in {"read", "write"}:
            raise ValueError("Unsupported BLE GATT operation")
        characteristic = payload.get("characteristic")
        allowed_key = "read_characteristics" if operation == "read" else "write_characteristics"
        if not isinstance(characteristic, str) or characteristic.lower() not in {
                value.lower() for value in d.settings.get(allowed_key, [])}:
            raise PermissionError("BLE characteristic is not in the configured allow-list")
        if operation == "read":
            return {"protocol": "Bluetooth LE GATT", "operation": "read",
                    "characteristic": characteristic, "value_hex": self._run(d, "read", characteristic)}
        _approved(approved, d)
        value_hex = payload.get("value_hex")
        if not isinstance(value_hex, str) or len(value_hex) > 512 or len(value_hex) % 2:
            raise ValueError("BLE value_hex must be an even-length hex string of at most 256 bytes")
        try:
            value = bytes.fromhex(value_hex)
        except ValueError as exc:
            raise ValueError("BLE value_hex must contain only hexadecimal characters") from exc
        return {"protocol": "Bluetooth LE GATT", "operation": "write",
                "characteristic": characteristic, "result": self._run(d, "write", characteristic, value)}


class CanBusDriver:
    """Short-lived CAN operations with explicit transmit arbitration-ID allow-list."""

    def _bus(self, d):
        try:
            import can
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: python-can") from exc
        interface = d.settings.get("interface", "socketcan")
        options = {"interface": interface, "channel": d.endpoint}
        # SocketCAN bitrate is configured on the host network interface (ip link);
        # python-can must not try to set it during Bus construction.
        if interface not in {"socketcan", "virtual"}:
            options["bitrate"] = int(d.settings.get("bitrate", 500000))
        return can.Bus(**options)

    def health(self, d):
        bus = self._bus(d)
        try:
            return {"reachable": True, "protocol": "CAN bus",
                    "interface": d.settings.get("interface", "socketcan")}
        finally:
            bus.shutdown()

    def capabilities(self, d):
        return {"protocol": "CAN bus", "operations": ["receive", "send"],
                "interface": d.settings.get("interface", "socketcan"),
                "bitrate": d.settings.get("bitrate", 500000),
                "tx_arbitration_ids": d.settings.get("tx_arbitration_ids", []),
                "max_data_bytes": 8}

    def execute(self, d, operation, payload, approved):
        if operation not in {"receive", "send"}:
            raise ValueError("Unsupported CAN operation")
        if operation == "receive":
            timeout = payload.get("timeout_seconds", 1.0)
            if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0.1 <= timeout <= 5:
                raise ValueError("CAN receive timeout must be between 0.1 and 5 seconds")
        else:
            _approved(approved, d)
            arbitration_id = _bounded_int(payload.get("arbitration_id"), "arbitration_id", 0, 0x1FFFFFFF)
            if arbitration_id not in d.settings.get("tx_arbitration_ids", []):
                raise PermissionError("CAN arbitration ID is not in the configured transmit allow-list")
            data = payload.get("data")
            if (not isinstance(data, list) or len(data) > 8
                    or any(not isinstance(byte, int) or isinstance(byte, bool) or not 0 <= byte <= 255 for byte in data)):
                raise ValueError("Classic CAN data must contain 0 to 8 byte values")
        bus = self._bus(d)
        try:
            if operation == "receive":
                message = bus.recv(timeout=float(timeout))
                if message is None:
                    return {"protocol": "CAN bus", "received": False}
                return {"protocol": "CAN bus", "received": True,
                        "arbitration_id": message.arbitration_id,
                        "is_extended_id": message.is_extended_id,
                        "data": list(message.data), "timestamp": message.timestamp}
            try:
                import can
                message = can.Message(arbitration_id=arbitration_id, data=bytes(data),
                                      is_extended_id=arbitration_id > 0x7FF)
                bus.send(message, timeout=d.timeout_seconds)
            except (ValueError, TypeError):
                raise
            except Exception as exc:
                raise HardwareError("CAN frame transmission failed") from exc
            return {"protocol": "CAN bus", "sent": True, "arbitration_id": arbitration_id,
                    "data": data, "is_extended_id": message.is_extended_id}
        finally:
            bus.shutdown()


class OscUdpDriver:
    """Allow-listed OSC-over-UDP output. UDP delivery cannot be remotely confirmed."""
    def health(self, d):
        return {"reachable": False, "protocol": "OSC over UDP",
                "probe": "not_supported", "reason": "OSC has no standard health acknowledgement"}

    def capabilities(self, d):
        return {"protocol": "OSC over UDP", "operations": ["send"],
                "address_allowlist": d.settings.get("address_allowlist", []),
                "delivery_confirmation": "not_available"}

    def execute(self, d, operation, payload, approved):
        if operation != "send":
            raise ValueError("OSC supports only send")
        _approved(approved, d)
        address = payload.get("address")
        if not isinstance(address, str) or address not in d.settings.get("address_allowlist", []):
            raise PermissionError("OSC address is not in the configured allow-list")
        args = payload.get("args", [])
        if (not isinstance(args, list) or len(args) > 32
                or any(not isinstance(v, (str, int, float, bool)) or isinstance(v, float) and not math.isfinite(v)
                       for v in args)):
            raise ValueError("OSC args must contain at most 32 finite scalar values")
        try:
            from pythonosc.udp_client import SimpleUDPClient
            host = d.endpoint
            if not d.port:
                raise ValueError("OSC UDP port is required")
            client = SimpleUDPClient(host, int(d.port))
            client.send_message(address, args)
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: python-osc") from exc
        except HardwareError:
            raise
        except Exception as exc:
            raise HardwareError("OSC UDP send failed") from exc
        return {"protocol": "OSC over UDP", "address": address,
                "arguments": len(args), "delivery": "unconfirmed_udp_send"}


class ArtNetDriver:
    """Minimal Art-Net ArtDMX sender with a strict universe allow-list."""
    def health(self, d):
        return {"reachable": False, "protocol": "Art-Net",
                "probe": "not_supported", "reason": "ArtDMX has no standard delivery acknowledgement"}

    def capabilities(self, d):
        return {"protocol": "Art-Net ArtDMX", "operations": ["send_dmx"],
                "universe_allowlist": d.settings.get("universe_allowlist", []),
                "maximum_channels": 512, "delivery_confirmation": "not_available"}

    def execute(self, d, operation, payload, approved):
        if operation != "send_dmx":
            raise ValueError("Art-Net supports only send_dmx")
        _approved(approved, d)
        universe = _bounded_int(payload.get("universe"), "universe", 0, 32767)
        if universe not in d.settings.get("universe_allowlist", []):
            raise PermissionError("Art-Net universe is not in the configured allow-list")
        values = payload.get("values")
        if (not isinstance(values, list) or not 2 <= len(values) <= 512
                or len(values) % 2 != 0
                or any(not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 255 for v in values)):
            raise ValueError("Art-Net DMX values must contain an even 2 to 512 byte values")
        length = len(values)
        packet = (b"Art-Net\x00" + (0x5000).to_bytes(2, "little")
                  + (14).to_bytes(2, "big") + bytes([0, 0])
                  + universe.to_bytes(2, "little") + length.to_bytes(2, "big")
                  + bytes(values))
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(d.timeout_seconds)
                sent = sock.sendto(packet, (d.endpoint, d.port or 6454))
        except OSError as exc:
            raise HardwareError("Art-Net UDP send failed") from exc
        return {"protocol": "Art-Net ArtDMX", "universe": universe,
                "channels": length, "bytes_sent": sent,
                "delivery": "unconfirmed_udp_send"}


_SACN_SEQUENCE_LOCK = threading.Lock()
_SACN_SEQUENCE: dict[str, int] = {}


def _next_sacn_sequence(device_id: str, explicit: Any = None) -> int:
    with _SACN_SEQUENCE_LOCK:
        if explicit is not None:
            value = _bounded_int(explicit, "sequence", 0, 255)
        else:
            value = (_SACN_SEQUENCE.get(device_id, 255) + 1) & 0xFF
        _SACN_SEQUENCE[device_id] = value
        return value


class SacnDriver:
    """E1.31 sACN DMX output with fixed source identity and universe allow-list."""
    @staticmethod
    def _pdu(body: bytes) -> bytes:
        length = len(body) + 2
        if length > 0x0FFF:
            raise ValueError("sACN protocol data unit exceeds its length field")
        return (0x7000 | length).to_bytes(2, "big") + body

    def health(self, d):
        return {"reachable": False, "protocol": "sACN E1.31",
                "probe": "not_supported", "reason": "E1.31 data output has no delivery acknowledgement"}

    def capabilities(self, d):
        return {"protocol": "sACN E1.31", "operations": ["send_dmx"],
                "universe_allowlist": d.settings.get("universe_allowlist", []),
                "maximum_channels": 512, "priority": d.settings.get("priority", 100),
                "delivery_confirmation": "not_available"}

    def execute(self, d, operation, payload, approved):
        if operation != "send_dmx":
            raise ValueError("sACN supports only send_dmx")
        _approved(approved, d)
        universe = _bounded_int(payload.get("universe"), "universe", 1, 63999)
        if universe not in d.settings.get("universe_allowlist", []):
            raise PermissionError("sACN universe is not in the configured allow-list")
        values = payload.get("values")
        if (not isinstance(values, list) or not 1 <= len(values) <= 512
                or any(not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 255 for v in values)):
            raise ValueError("sACN DMX values must contain 1 to 512 byte values")
        cid = uuid.UUID(str(d.settings["source_cid"])).bytes
        source_name = d.settings.get("source_name", "NEXORA-X").encode("utf-8").ljust(64, b"\x00")
        priority = d.settings.get("priority", 100)
        sequence = _next_sacn_sequence(d.device_id, payload.get("sequence"))
        property_values = bytes([0]) + bytes(values)  # DMX start code followed by slots
        dmp = self._pdu(bytes([0x02, 0xA1]) + (0).to_bytes(2, "big")
                        + (1).to_bytes(2, "big") + len(property_values).to_bytes(2, "big")
                        + property_values)
        framing = self._pdu((0x00000002).to_bytes(4, "big") + source_name
                            + bytes([priority]) + (0).to_bytes(2, "big")
                            + bytes([sequence, 0]) + universe.to_bytes(2, "big") + dmp)
        root = self._pdu((0x00000004).to_bytes(4, "big") + cid + framing)
        packet = (0x0010).to_bytes(2, "big") + (0).to_bytes(2, "big")
        packet += b"ASC-E1.17\x00\x00\x00" + root
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(d.timeout_seconds)
                if d.endpoint.startswith("239.") or d.endpoint.startswith("224."):
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                sent = sock.sendto(packet, (d.endpoint, d.port or 5568))
        except OSError as exc:
            raise HardwareError("sACN UDP send failed") from exc
        return {"protocol": "sACN E1.31", "universe": universe,
                "channels": len(values), "bytes_sent": sent,
                "delivery": "unconfirmed_udp_send"}


class MidiDriver:
    """Send only explicitly allow-listed MIDI messages to one configured output."""
    def health(self, d):
        try:
            import mido
            port = mido.open_output(d.endpoint)
            port.close()
            return {"reachable": True, "protocol": "MIDI", "port_opened": True}
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: mido and python-rtmidi") from exc
        except Exception as exc:
            raise HardwareError("Configured MIDI output could not be opened") from exc

    def capabilities(self, d):
        return {"protocol": "MIDI", "operations": ["send"],
                "configured_output": d.endpoint,
                "message_allowlist": d.settings.get("message_allowlist",
                    ["note_on", "note_off", "control_change", "program_change"]),
                "delivery_confirmation": "local_output_only"}

    def execute(self, d, operation, payload, approved):
        if operation != "send":
            raise ValueError("MIDI supports only send")
        _approved(approved, d)
        message_type = payload.get("type")
        if message_type not in d.settings.get("message_allowlist",
                ["note_on", "note_off", "control_change", "program_change"]):
            raise PermissionError("MIDI message type is not in the configured allow-list")
        try:
            import mido
            fields = {key: value for key, value in payload.items() if key != "type"}
            message = mido.Message(message_type, **fields)
            port = mido.open_output(d.endpoint)
            try:
                port.send(message)
            finally:
                port.close()
        except ImportError as exc:
            raise HardwareError("Install NEXORA-X hardware extras: mido and python-rtmidi") from exc
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid MIDI message fields") from exc
        except Exception as exc:
            raise HardwareError("MIDI output send failed") from exc
        return {"protocol": "MIDI", "message_type": message_type,
                "delivery": "unconfirmed_local_output"}


class PluginDriver:
    """Load reviewed vendor drivers through the nexora.hardware.drivers entry-point group.

    Loading an entry point executes trusted package code. Install plugins only on a
    dedicated hardware worker after package/source review and deployment verification.
    """
    API_VERSION = 1

    def __init__(self):
        self._plugins = None
        self._lock = threading.Lock()

    @classmethod
    def _validate(cls, adapter):
        for method in ("health", "capabilities", "execute"):
            if not callable(getattr(adapter, method, None)):
                raise HardwareError("Vendor plugin does not implement the hardware driver contract")
        if getattr(adapter, "API_VERSION", None) != cls.API_VERSION:
            raise HardwareError("Vendor plugin API version is incompatible")
        for field_name in ("VENDOR", "MODEL_FAMILY"):
            value = getattr(adapter, field_name, None)
            if not isinstance(value, str) or not value.strip() or len(value) > 120:
                raise HardwareError("Vendor plugin metadata is incomplete")
        return adapter

    def _load(self):
        with self._lock:
            if self._plugins is None:
                plugins = {}
                for entry in importlib.metadata.entry_points(group="nexora.hardware.drivers"):
                    if entry.name in plugins:
                        raise HardwareError("Duplicate hardware driver plugin")
                    factory = entry.load()
                    if not callable(factory):
                        raise HardwareError("Vendor plugin entry point must expose a factory")
                    plugins[entry.name] = self._validate(factory())
                self._plugins = plugins
        return self._plugins

    def _get(self, d):
        name = str(d.settings.get("plugin", ""))
        plugins = self._load()
        if name not in plugins:
            raise HardwareError("Configured vendor hardware plugin is not installed")
        return plugins[name]

    def health(self, d):
        return self._get(d).health(d)

    def capabilities(self, d):
        return self._get(d).capabilities(d)

    def execute(self, d, operation, payload, approved):
        return self._get(d).execute(d, operation, payload, approved)


from nexora.hardware.transports import (
    AudioInputDriver, BluetoothRfcommDriver, TcpJsonDriver, UdpJsonDriver,
    UsbHidDriver, VideoCaptureDriver,
)

_DRIVER_IMPL={"modbus-tcp":ModbusTcpDriver(),"scpi-tcp":ScpiTcpDriver(),
              "serial-json":SerialJsonDriver(),"mqtt":MqttDriver(),
              "opcua":OpcUaDriver(),"http-json":HttpJsonDriver(),"ble-gatt":BleGattDriver(),"can-bus":CanBusDriver(),"osc-udp":OscUdpDriver(),
              "artnet":ArtNetDriver(),"sacn":SacnDriver(),"midi":MidiDriver(),"plugin":PluginDriver(),"tcp-json":TcpJsonDriver(),"udp-json":UdpJsonDriver(),"bluetooth-rfcomm":BluetoothRfcommDriver(),"usb-hid":UsbHidDriver(),"video-capture":VideoCaptureDriver(),"audio-input":AudioInputDriver()}


def configured_devices() -> list[DeviceConfig]:
    raw=os.getenv("NEXORA_HARDWARE_DEVICES")
    if raw is None: raw=getattr(settings,"hardware_devices_json","[]")
    try: items=json.loads(raw or "[]")
    except json.JSONDecodeError as exc: raise RuntimeError("NEXORA_HARDWARE_DEVICES must be valid JSON") from exc
    if not isinstance(items,list) or len(items)>128: raise RuntimeError("Hardware configuration must be an array of at most 128 devices")
    devices=[DeviceConfig.parse(item) for item in items]
    ids=[d.device_id for d in devices]
    if len(ids)!=len(set(ids)): raise RuntimeError("Hardware device ids must be unique")
    return devices


def device_status() -> list[dict[str,Any]]:
    return [{"device_id":d.device_id,"workspace_id":d.workspace_id,"domain":d.domain,"driver":d.driver,
             "configured":True,"enabled":d.enabled,"connection":"not_checked"}
            for d in configured_devices()]


def get_device(device_id: str) -> DeviceConfig:
    for d in configured_devices():
        if d.device_id==device_id and d.enabled: return d
    raise KeyError("Hardware device not found or disabled")


def device_health(device_id: str) -> dict[str,Any]:
    d=get_device(device_id)
    try: result=_DRIVER_IMPL[d.driver].health(d)
    except (HardwareError,ValueError,PermissionError): raise
    except Exception as exc: raise HardwareError("Hardware health check failed") from exc
    return {"device_id":d.device_id,"domain":d.domain,"driver":d.driver,
            "hardware_connected":bool(result.get("reachable")),"result":result}


def device_capabilities(device_id: str) -> dict[str,Any]:
    d=get_device(device_id)
    return {"device_id":d.device_id,"domain":d.domain,"driver":d.driver,
            "hardware_connected":"not_checked","capabilities":_DRIVER_IMPL[d.driver].capabilities(d)}


def operation_requires_approval(device_id: str, operation: str,
                               payload: dict[str, Any]) -> bool:
    """Classify configured driver operations without opening a hardware transport."""
    device = get_device(device_id)
    if device.driver == "modbus-tcp":
        return operation in {"write_registers", "write_coil"}
    if device.driver == "scpi-tcp":
        command = payload.get("command")
        return operation == "scpi" and (
            not isinstance(command, str) or command.strip().upper() not in _SCPI_SAFE
        )
    if device.driver == "mqtt":
        return operation == "publish"
    if device.driver == "opcua":
        return operation == "write"
    if device.driver == "serial-json":
        return operation == "command"
    if device.driver == "http-json":
        return operation == "command"
    if device.driver == "ble-gatt":
        return operation == "write"
    if device.driver == "can-bus":
        return operation == "send"
    if device.driver in {"osc-udp", "artnet", "sacn", "midi", "udp-json"}:
        return True
    if device.driver in {"tcp-json", "bluetooth-rfcomm"}:
        return operation == "request" and payload.get("command") not in device.settings.get("read_only_commands", [])
    if device.driver == "usb-hid":
        return operation == "write_report"
    if device.driver == "plugin":
        plugin = _DRIVER_IMPL["plugin"]._get(device)
        classifier = getattr(plugin, "requires_approval", None)
        return bool(classifier(operation, payload)) if callable(classifier) else True
    return False


def execute_device(device_id: str, operation: str, payload: dict[str,Any], approved: bool=False) -> dict[str,Any]:
    d=get_device(device_id)
    if not isinstance(payload,dict) or len(json.dumps(payload))>16384: raise ValueError("Device payload must be a JSON object under 16 KiB")
    started=time.monotonic()
    try:
        result=_DRIVER_IMPL[d.driver].execute(d,operation,payload,approved)
    except (HardwareError,ValueError,PermissionError): raise
    except (OSError,TimeoutError,ConnectionError) as exc: raise HardwareError("Hardware transport failed") from exc
    except Exception as exc: raise HardwareError("Hardware driver operation failed") from exc
    unconfirmed = result.get("delivery") in {"unconfirmed_udp_send", "unconfirmed_local_output"}
    return {"device_id":d.device_id,"domain":d.domain,"driver":d.driver,
            "operation":operation,"hardware_connected":not unconfirmed,"executed":True,
            "delivery_confirmed":not unconfirmed,
            "duration_ms":round((time.monotonic()-started)*1000,2),"result":result}
