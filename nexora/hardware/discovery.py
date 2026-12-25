"""Safe local hardware inventory discovery.

The default mode reads OS metadata only. BLE scanning and video-device probing
are opt-in because they actively access nearby radios or capture interfaces.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import hashlib
import socket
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
            "instance_hint": hashlib.sha256(str(item.get("path", "")).encode("utf-8")).hexdigest()[:20]
                if item.get("path") else None,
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


def discover(*, scan_bluetooth: bool = False, probe_video: bool = False,
             bluetooth_timeout: float = 5.0, max_video_index: int = 4) -> dict[str, Any]:
    """Return local device metadata; active probes require explicit opt-in."""
    if not 1.0 <= bluetooth_timeout <= 15.0:
        raise ValueError("bluetooth_timeout must be between 1 and 15 seconds")
    if not 0 <= max_video_index <= 16:
        raise ValueError("max_video_index must be between 0 and 16")
    result: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "active_optional_probes" if scan_bluetooth or probe_video else "local_metadata_only",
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
    }
    if scan_bluetooth:
        result["bluetooth_le_devices"] = asyncio.run(_ble_devices(bluetooth_timeout))
    if probe_video:
        result["video_capture_devices"] = _video_devices(max_video_index)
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
    parser.add_argument("--max-video-index", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = discover(scan_bluetooth=args.scan_bluetooth,
                          probe_video=args.probe_video,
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
