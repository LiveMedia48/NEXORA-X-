"""Extra transport drivers for NEXORA-X."""
from __future__ import annotations

import json
import socket
from typing import Any

from .drivers import DeviceConfig, HardwareError, _approved, _bounded_int


class TcpJsonDriver:
    """Generic newline-delimited JSON over Wi-Fi or Ethernet."""
    def health(self, d: DeviceConfig) -> dict[str, Any]:
        try:
            with socket.create_connection((d.endpoint, int(d.port)), timeout=d.timeout_seconds):
                return {"reachable": True, "protocol": "TCP/IP", "transport": "Wi-Fi/Ethernet"}
        except OSError as exc:
            raise HardwareError("TCP endpoint is unreachable") from exc

    def capabilities(self, d: DeviceConfig) -> dict[str, Any]:
        return {"protocol": "TCP/IP JSON", "operations": ["request"],
                "command_allowlist": d.settings.get("command_allowlist", []),
                "read_only_commands": d.settings.get("read_only_commands", []),
                "framing": "newline-delimited JSON"}

    def execute(self, d: DeviceConfig, operation: str, payload: dict[str, Any], approved: bool):
        if operation != "request":
            raise ValueError("TCP JSON supports only request")
        command = payload.get("command")
        if command not in d.settings.get("command_allowlist", []):
            raise PermissionError("TCP command is not allow-listed")
        if command not in d.settings.get("read_only_commands", []):
            _approved(approved, d)
        data = payload.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("TCP JSON data must be an object")
        try:
            packet = json.dumps({"command": command, "data": data},
                                separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
        except (TypeError, ValueError) as exc:
            raise ValueError("TCP JSON data must contain finite JSON values") from exc
        if len(packet) > 8192:
            raise ValueError("TCP request exceeds 8 KiB")
        try:
            with socket.create_connection((d.endpoint, int(d.port)), timeout=d.timeout_seconds) as sock:
                sock.settimeout(d.timeout_seconds)
                sock.sendall(packet)
                response = bytearray()
                while len(response) <= 8192:
                    chunk = sock.recv(min(1024, 8193 - len(response)))
                    if not chunk:
                        break
                    response.extend(chunk)
                    if b"\n" in chunk:
                        break
            if not response or len(response) > 8192 or b"\n" not in response:
                raise HardwareError("TCP response is empty, unterminated, or exceeds 8 KiB")
            first_line = bytes(response).split(b"\n", 1)[0].decode("utf-8")
            result = json.loads(first_line)
            if not isinstance(result, dict):
                raise HardwareError("TCP response must be a JSON object")
            return {"protocol": "TCP/IP JSON", "response": result}
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise HardwareError("TCP JSON exchange failed") from exc


class UdpJsonDriver:
    """One-way JSON datagrams over Wi-Fi or Ethernet."""
    def health(self, d):
        return {"reachable": False, "protocol": "UDP/IP JSON", "probe": "not_supported"}

    def capabilities(self, d):
        return {"protocol": "UDP/IP JSON", "operations": ["send"],
                "delivery_confirmation": "not_available",
                "command_allowlist": d.settings.get("command_allowlist", [])}

    def execute(self, d, operation, payload, approved):
        if operation != "send":
            raise ValueError("UDP JSON supports only send")
        command = payload.get("command")
        if command not in d.settings.get("command_allowlist", []):
            raise PermissionError("UDP command is not allow-listed")
        if command not in d.settings.get("read_only_commands", []):
            _approved(approved, d)
        data = payload.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("UDP JSON data must be an object")
        try:
            packet = json.dumps({"command": command, "data": data},
                                separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("UDP JSON data must contain finite JSON values") from exc
        if len(packet) > 1400:
            raise ValueError("UDP payload exceeds 1400 bytes")
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sent = sock.sendto(packet, (d.endpoint, int(d.port)))
        except OSError as exc:
            raise HardwareError("UDP JSON send failed") from exc
        return {"protocol": "UDP/IP JSON", "bytes_sent": sent,
                "delivery": "unconfirmed_udp_send"}


class BluetoothRfcommDriver:
    """Bluetooth Classic RFCOMM using an explicit MAC address and channel."""
    def _socket(self):
        if not hasattr(socket, "AF_BLUETOOTH"):
            raise HardwareError("Bluetooth RFCOMM is unavailable in this OS runtime")
        return socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                             getattr(socket, "BTPROTO_RFCOMM", 3))

    def health(self, d):
        sock = self._socket()
        try:
            sock.settimeout(d.timeout_seconds)
            sock.connect((d.endpoint, int(d.port or 1)))
            return {"reachable": True, "protocol": "Bluetooth Classic RFCOMM"}
        except OSError as exc:
            raise HardwareError("Bluetooth RFCOMM device is unreachable") from exc
        finally:
            sock.close()

    def capabilities(self, d):
        return {"protocol": "Bluetooth Classic RFCOMM", "operations": ["request"],
                "channel": d.port, "command_allowlist": d.settings.get("command_allowlist", []),
                "read_only_commands": d.settings.get("read_only_commands", [])}

    def execute(self, d, operation, payload, approved):
        if operation != "request":
            raise ValueError("Bluetooth RFCOMM supports only request")
        command = payload.get("command")
        if command not in d.settings.get("command_allowlist", []):
            raise PermissionError("Bluetooth command is not allow-listed")
        if command not in d.settings.get("read_only_commands", []):
            _approved(approved, d)
        data = payload.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("Bluetooth JSON data must be an object")
        packet = json.dumps({"command": command, "data": data},
                            separators=(",", ":"), allow_nan=False).encode() + b"\n"
        if len(packet) > 4096:
            raise ValueError("Bluetooth request exceeds 4 KiB")
        sock = self._socket()
        try:
            sock.settimeout(d.timeout_seconds)
            sock.connect((d.endpoint, int(d.port or 1)))
            sock.sendall(packet)
            response = bytearray()
            while len(response) <= 4096:
                chunk = sock.recv(min(1024, 4097 - len(response)))
                if not chunk:
                    break
                response.extend(chunk)
                if b"\n" in chunk:
                    break
            if not response or len(response) > 4096:
                raise HardwareError("Bluetooth response is empty or exceeds 4 KiB")
            first_line = bytes(response).split(b"\n", 1)[0].decode("utf-8")
            result = json.loads(first_line)
            if not isinstance(result, dict):
                raise HardwareError("Bluetooth response must be a JSON object")
            return {"protocol": "Bluetooth Classic RFCOMM", "response": result}
        except (OSError, UnicodeError, json.JSONDecodeError, IndexError) as exc:
            raise HardwareError("Bluetooth RFCOMM exchange failed") from exc
        finally:
            sock.close()


class UsbHidDriver:
    """USB HID using an explicit vendor:product ID pair."""
    def _open(self, d):
        try:
            import hid
        except ImportError as exc:
            raise HardwareError("Install the optional hidapi package") from exc
        vendor, product = (int(part, 16) for part in d.endpoint.split(":"))
        device = hid.device()
        try:
            serial = d.settings.get("serial_number")
            if serial:
                device.open(vendor, product, serial)
            else:
                device.open(vendor, product)
            return device
        except Exception as exc:
            device.close()
            raise HardwareError("USB HID device could not be opened") from exc

    def health(self, d):
        device = self._open(d)
        try:
            return {"reachable": True, "protocol": "USB HID"}
        finally:
            device.close()

    def capabilities(self, d):
        return {"protocol": "USB HID", "operations": ["read_report", "write_report"],
                "vendor_product_id": d.endpoint, "write_report_ids": d.settings.get("write_report_ids", []),
                "writes_require_approval": True}

    def execute(self, d, operation, payload, approved):
        report_id = None
        data = None
        if operation == "read_report":
            report_id = _bounded_int(payload.get("report_id", 0), "report_id", 0, 255)
        elif operation == "write_report":
            _approved(approved, d)
            report_id = _bounded_int(payload.get("report_id"), "report_id", 1, 255)
            data = payload.get("data")
            if (not isinstance(data, list) or not 1 <= len(data) <= d.settings.get("report_length", 64)
                    or any(not isinstance(x, int) or isinstance(x, bool) or not 0 <= x <= 255 for x in data)):
                raise ValueError("USB HID data must be a bounded byte array")
            if report_id not in d.settings.get("write_report_ids", []):
                raise PermissionError("USB HID report ID is not allow-listed")
        else:
            raise ValueError("Unsupported USB HID operation")
        device = self._open(d)
        try:
            if operation == "read_report":
                received = device.read(d.settings.get("report_length", 64),
                                       int(d.timeout_seconds * 1000))
                return {"protocol": "USB HID", "report_id": report_id, "data": list(received)}
            return {"protocol": "USB HID", "bytes_written": device.write([report_id, *data])}
        finally:
            device.close()


class VideoCaptureDriver:
    """UVC capture input, including HDMI-to-USB capture cards."""
    def _open(self, d):
        if d.settings.get("capture_enabled") is not True:
            raise PermissionError("Video capture is disabled in configuration")
        try:
            import cv2
        except ImportError as exc:
            raise HardwareError("Install the optional opencv-python-headless package") from exc
        source = int(d.endpoint) if d.endpoint.isdigit() else d.endpoint
        capture = cv2.VideoCapture(source)
        if not capture.isOpened():
            capture.release()
            raise HardwareError("Video capture device could not be opened")
        return capture

    def health(self, d):
        capture = self._open(d)
        try:
            return {"reachable": True, "protocol": "UVC/video capture",
                    "width": int(capture.get(3)), "height": int(capture.get(4))}
        finally:
            capture.release()

    def capabilities(self, d):
        return {"protocol": "UVC/video capture", "operations": ["capture_metadata"],
                "capture_enabled": d.settings.get("capture_enabled", False),
                "sources": ["USB webcam", "HDMI-to-USB UVC capture card"]}

    def execute(self, d, operation, payload, approved):
        if operation != "capture_metadata":
            raise ValueError("Video capture supports only capture_metadata")
        capture = self._open(d)
        try:
            ok, frame = capture.read()
            if not ok or frame is None:
                raise HardwareError("Video capture returned no frame")
            return {"protocol": "UVC/video capture", "width": int(frame.shape[1]),
                    "height": int(frame.shape[0])}
        finally:
            capture.release()


class AudioInputDriver:
    """Read-only audio input level meter; never plays audio."""
    def _device(self, d):
        try:
            import sounddevice as sd
            info = sd.query_devices(int(d.endpoint))
            if int(info["max_input_channels"]) < d.settings.get("channels", 1):
                raise HardwareError("Audio device has insufficient input channels")
            return sd, info
        except HardwareError:
            raise
        except Exception as exc:
            raise HardwareError("Audio input device is unavailable") from exc

    def health(self, d):
        _, info = self._device(d)
        return {"reachable": True, "protocol": "OS audio input",
                "device_name": str(info["name"]),
                "max_input_channels": int(info["max_input_channels"])}

    def capabilities(self, d):
        return {"protocol": "OS audio input", "operations": ["input_meter"],
                "capture_enabled": d.settings.get("capture_enabled", False),
                "channels": d.settings.get("channels", 1), "playback": False}

    def execute(self, d, operation, payload, approved):
        if operation != "input_meter":
            raise ValueError("Audio input supports only input_meter")
        if d.settings.get("capture_enabled") is not True:
            raise PermissionError("Audio capture is disabled in configuration")
        sd, info = self._device(d)
        duration = payload.get("duration_seconds", 0.25)
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not 0.1 <= duration <= 1.0:
            raise ValueError("Audio meter duration must be between 0.1 and 1.0 seconds")
        rate = min(48000, max(8000, int(info["default_samplerate"])))
        try:
            samples = sd.rec(int(rate * duration), samplerate=rate,
                             channels=d.settings.get("channels", 1), device=int(d.endpoint),
                             dtype="float32", blocking=True)
            flat = samples.reshape(-1)
            rms = float((sum(float(x) * float(x) for x in flat) / max(1, len(flat))) ** 0.5)
            return {"protocol": "OS audio input", "sample_rate": rate,
                    "samples": len(flat), "rms": round(rms, 8)}
        except Exception as exc:
            raise HardwareError("Audio input capture failed") from exc
