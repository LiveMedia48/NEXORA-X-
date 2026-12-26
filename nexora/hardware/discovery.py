"""Safe local hardware inventory discovery.

The default mode reads OS metadata only. BLE scanning and video-device probing
are opt-in because they actively access nearby radios or capture interfaces.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import socket
import time
from threading import Event, Lock
from datetime import datetime, timezone
from typing import Any


def _serial_devices() -> list[dict[str, Any]]:
    try:
        from serial.tools import list_ports
        return [{
            "port": item.device,
            "description": item.description,
            "manufacturer": item.manufacturer,
            "product": item.product,
            "vid": item.vid,
            "pid": item.pid,
            "serial_number_present": bool(item.serial_number),
            "transport_hint": "serial-json",
        } for item in list_ports.comports()]
    except ImportError:
        return []


def _hid_devices() -> list[dict[str, Any]]:
    try:
        import hid
        return [{
            "vendor_id": item.get("vendor_id"),
            "product_id": item.get("product_id"),
            "manufacturer": item.get("manufacturer_string"),
            "product": item.get("product_string"),
            "serial_number_present": bool(item.get("serial_number")),
            "usage_page": item.get("usage_page"),
            "interface_number": item.get("interface_number"),
            "transport_hint": "usb-hid",
        } for item in hid.enumerate()]
    except ImportError:
        return []


def _audio_devices() -> list[dict[str, Any]]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        return [{
            "index": index,
            "name": str(item["name"]),
            "input_channels": int(item["max_input_channels"]),
            "output_channels": int(item["max_output_channels"]),
            "sample_rate": int(item["default_samplerate"]),
            "transport_hint": "audio-input" if int(item["max_input_channels"]) else "OS audio output",
        } for index, item in enumerate(devices)]
    except ImportError:
        return []


def _network_interfaces() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, name in socket.if_nameindex():
        rows.append({"index": index, "name": name, "transport_hints": ["tcp-json", "udp-json", "http-json"]})
    try:
        import psutil
        addresses = psutil.net_if_addrs()
        for row in rows:
            row["addresses"] = [
                {"family": str(addr.family), "address": addr.address}
                for addr in addresses.get(row["name"], [])
                if addr.family in {socket.AF_INET, socket.AF_INET6}
            ]
    except ImportError:
        pass
    return rows


async def _ble_devices(timeout: float) -> list[dict[str, Any]]:
    try:
        from bleak import BleakScanner
    except ImportError:
        return []
    found = await BleakScanner.discover(timeout=timeout)
    return [{
        "address": device.address,
        "name": device.name,
        "rssi": getattr(device, "rssi", None),
        "transport_hint": "ble-gatt",
        "note": "Discovered advertisement only; not paired or connected.",
    } for device in found]


def _video_devices(max_index: int) -> list[dict[str, Any]]:
    try:
        import cv2
    except ImportError:
        return []
    rows = []
    for index in range(max_index + 1):
        capture = cv2.VideoCapture(index)
        try:
            if capture.isOpened():
                rows.append({
                    "index": index,
                    "width": int(capture.get(3)),
                    "height": int(capture.get(4)),
                    "transport_hint": "video-capture",
                    "note": "Capture device opened for identification; no frame was read.",
                })
        finally:
            capture.release()
    return rows



_MDNS_SERVICE_TYPES = (
    "_http._tcp.local.", "_https._tcp.local.", "_ipp._tcp.local.",
    "_printer._tcp.local.", "_airplay._tcp.local.", "_raop._tcp.local.",
    "_googlecast._tcp.local.", "_osc._udp.local.", "_midi._udp.local.",
    "_smb._tcp.local.", "_ssh._tcp.local.", "_rtsp._tcp.local.",
)


def _mdns_services(timeout: float, limit: int) -> tuple[list[dict[str, Any]], str | None]:
    """Browse common DNS-SD service types; never connect to discovered endpoints."""
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except ImportError:
        return [], "mDNS/DNS-SD adapter unavailable; install the optional hardware dependencies."
    rows: list[dict[str, Any]] = []
    lock = Lock()

    class Listener(ServiceListener):
        def add_service(self, zc, service_type, name):
            with lock:
                if len(rows) >= limit:
                    return
            info = zc.get_service_info(service_type, name, timeout=500)
            if info is None:
                return
            try:
                addresses = [socket.inet_ntop(socket.AF_INET6 if len(raw) == 16 else socket.AF_INET, raw)
                             for raw in info.addresses]
            except (OSError, ValueError):
                addresses = []
            row = {
                "service_type": service_type,
                "instance": name[:255],
                "host": str(info.server or "")[:255],
                "port": int(info.port),
                "addresses": addresses[:8],
                "transport_hint": "mdns-dns-sd",
            }
            with lock:
                if len(rows) < limit and row not in rows:
                    rows.append(row)

        def update_service(self, zc, service_type, name):
            self.add_service(zc, service_type, name)

        def remove_service(self, zc, service_type, name):
            return None

    zc = Zeroconf()
    browsers = []
    try:
        listener = Listener()
        browsers = [ServiceBrowser(zc, service_type, listener)
                    for service_type in _MDNS_SERVICE_TYPES]
        Event().wait(timeout)
    except Exception:
        return rows, "mDNS browsing failed; no service identity was inferred."
    finally:
        for browser in browsers:
            try:
                browser.cancel()
            except Exception:
                pass
        zc.close()
    return rows, None


def _ssdp_services(timeout: float, limit: int) -> tuple[list[dict[str, Any]], str | None]:
    """Send bounded SSDP M-SEARCH to the standard multicast group only."""
    message = (
        "M-SEARCH * HTTP/1.1\\r\\n"
        "HOST: 239.255.255.250:1900\\r\\n"
        'MAN: "ssdp:discover"\\r\\n'
        f"MX: {min(2, max(1, int(timeout)))}\\r\\n"
        "ST: ssdp:all\\r\\n\\r\\n"
    ).encode("ascii")
    rows: list[dict[str, Any]] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.settimeout(min(0.5, timeout))
            sock.sendto(message, ("239.255.255.250", 1900))
            deadline = time.monotonic() + timeout
            while len(rows) < limit and time.monotonic() < deadline:
                try:
                    packet, peer = sock.recvfrom(8192)
                except socket.timeout:
                    continue
                headers: dict[str, str] = {}
                for line in packet.decode("iso-8859-1", errors="replace").split("\\r\\n")[1:]:
                    if ":" in line:
                        key, value = line.split(":", 1)
                        headers[key.strip().casefold()] = value.strip()[:1024]
                rows.append({
                    "source_address": peer[0],
                    "search_target": headers.get("st", ""),
                    "server": headers.get("server", ""),
                    "location": headers.get("location", ""),
                    "transport_hint": "ssdp-upnp",
                })
    except OSError:
        return rows, "SSDP multicast discovery is unavailable on this host or network."
    return rows, None


def discover(*, scan_bluetooth: bool = False, probe_video: bool = False,
             scan_network_services: bool = False, network_timeout: float = 3.0,
             bluetooth_timeout: float = 5.0, max_video_index: int = 4) -> dict[str, Any]:
    """Return local device metadata; active probes require explicit opt-in."""
    if not 1.0 <= bluetooth_timeout <= 15.0:
        raise ValueError("bluetooth_timeout must be between 1 and 15 seconds")
    if not 0 <= max_video_index <= 16:
        raise ValueError("max_video_index must be between 0 and 16")
    if not 1.0 <= network_timeout <= 5.0:
        raise ValueError("network_timeout must be between 1 and 5 seconds")
    result: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "active_optional_probes" if scan_bluetooth or probe_video or scan_network_services else "local_metadata_only",
        "safety": {
            "commands_sent": False,
            "devices_paired": False,
            "writes_performed": False,
            "audio_captured": False,
            "video_frames_read": False,
        },
        "network_interfaces": _network_interfaces(),
        "serial_ports": _serial_devices(),
        "usb_hid_devices": _hid_devices(),
        "audio_devices": _audio_devices(),
        "bluetooth_le_devices": [],
        "video_capture_devices": [],
        "network_services": {"mdns_dns_sd": [], "ssdp_upnp": []},
        "discovery_warnings": [],
    }
    if scan_bluetooth:
        result["bluetooth_le_devices"] = asyncio.run(_ble_devices(bluetooth_timeout))
    if probe_video:
        result["video_capture_devices"] = _video_devices(max_video_index)
    if scan_network_services:
        mdns, mdns_warning = _mdns_services(network_timeout, 50)
        ssdp, ssdp_warning = _ssdp_services(network_timeout, 50)
        result["network_services"] = {"mdns_dns_sd": mdns, "ssdp_upnp": ssdp}
        result["safety"]["network_multicast_probes_sent"] = True
        result["safety"]["unicast_hosts_scanned"] = False
        result["safety"]["service_endpoints_contacted"] = False
        result["discovery_warnings"] = [
            warning for warning in (mdns_warning, ssdp_warning) if warning
        ]
    else:
        result["safety"]["network_multicast_probes_sent"] = False
        result["safety"]["unicast_hosts_scanned"] = False
        result["safety"]["service_endpoints_contacted"] = False
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nexora-hardware-discover",
        description="Inventory local hardware interfaces without sending device commands.",
    )
    parser.add_argument("--scan-bluetooth", action="store_true",
                        help="explicitly scan BLE advertisements; does not pair or connect")
    parser.add_argument("--probe-video", action="store_true",
                        help="explicitly open video capture indices to identify UVC devices; reads no frames")
    parser.add_argument("--scan-network-services", action="store_true",
                        help="send bounded mDNS/SSDP multicast discovery; never scans unicast hosts")
    parser.add_argument("--max-video-index", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = discover(scan_bluetooth=args.scan_bluetooth,
                          probe_video=args.probe_video,
                          scan_network_services=args.scan_network_services,
                          max_video_index=args.max_video_index)
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for category in ("network_interfaces", "serial_ports", "usb_hid_devices",
                         "audio_devices", "bluetooth_le_devices", "video_capture_devices"):
            print(f"{category}: {len(report[category])}")
            for item in report[category]:
                print("  - " + json.dumps(item, ensure_ascii=False))
        print("No device commands, pairing, writes, audio capture or video frame reads were performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
