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
import platform
import re
import subprocess
from pathlib import Path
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


def _read_sysfs(path: Path, limit: int = 256) -> str | None:
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
        return value[:limit] if value else None
    except OSError:
        return None


def _linux_usb_devices(root: Path = Path("/sys/bus/usb/devices")) -> list[dict[str, Any]]:
    rows=[]
    try: paths=sorted(root.iterdir())[:512]
    except OSError: return rows
    for path in paths:
        vendor=_read_sysfs(path/"idVendor",16); product=_read_sysfs(path/"idProduct",16)
        if not vendor or not product: continue
        row={"bus_path":path.name,"vendor_id":"0x"+vendor.lower(),"product_id":"0x"+product.lower(),
             "transport_hint":"usb","serial_number_present":(path/"serial").exists()}
        for key,file in (("manufacturer","manufacturer"),("product","product"),("device_version","bcdDevice")):
            value=_read_sysfs(path/file)
            if value: row[key]=value
        rows.append(row)
    return rows


def _linux_pci_devices(root: Path = Path("/sys/bus/pci/devices")) -> list[dict[str, Any]]:
    rows=[]
    try: paths=sorted(root.iterdir())[:512]
    except OSError: return rows
    for path in paths:
        vendor=_read_sysfs(path/"vendor",16); device=_read_sysfs(path/"device",16)
        if not vendor or not device: continue
        row={"bus_path":path.name,"vendor_id":vendor.lower(),"device_id":device.lower(),
             "transport_hint":"pcie"}
        for key,file in (("class_code","class"),("subsystem_vendor_id","subsystem_vendor"),
                         ("subsystem_device_id","subsystem_device")):
            value=_read_sysfs(path/file,32)
            if value: row[key]=value
        try: row["driver"]=(path/"driver").resolve(strict=True).name
        except OSError: pass
        rows.append(row)
    return rows


def _windows_pnp_devices() -> tuple[list[dict[str, Any]],list[dict[str, Any]]]:
    script=(
        "$ErrorActionPreference='Stop'; "
        "$rows=Get-PnpDevice -PresentOnly | Select-Object -First 1024 | ForEach-Object { "
        "$ids=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_HardwareIds' -ErrorAction SilentlyContinue).Data; "
        "[pscustomobject]@{Class=$_.Class;FriendlyName=$_.FriendlyName;Status=$_.Status;"
        "InstanceId=$_.InstanceId;HardwareIds=@($ids | Select-Object -First 6)} }; "
        "$rows | ConvertTo-Json -Depth 4 -Compress"
    )
    try:
        done=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
            capture_output=True,text=True,timeout=12,check=False,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if done.returncode or len(done.stdout)>1_000_000: return [],[]
        raw=json.loads(done.stdout or "[]")
    except (OSError,subprocess.TimeoutExpired,json.JSONDecodeError): return [],[]
    if isinstance(raw,dict): raw=[raw]
    usb=[];pci=[]
    for item in raw[:1024]:
        if not isinstance(item,dict): continue
        ids=item.get("HardwareIds") or []
        if isinstance(ids,str): ids=[ids]
        text=" ".join(str(x) for x in ids[:6])
        vid=re.search(r"VID_([0-9A-F]{4})",text,re.I)
        pid=re.search(r"PID_([0-9A-F]{4})",text,re.I)
        ven=re.search(r"VEN_([0-9A-F]{4})",text,re.I)
        dev=re.search(r"DEV_([0-9A-F]{4})",text,re.I)
        instance=str(item.get("InstanceId") or "")
        hint=hashlib.sha256(instance.encode("utf-8")).hexdigest()[:20] if instance else None
        base={"manufacturer":item.get("Manufacturer"),"product":item.get("FriendlyName"),
              "device_class":item.get("Class"),"device_status":item.get("Status"),
              "instance_hint":hint}
        if vid and pid:
            usb.append({**base,"vendor_id":"0x"+vid.group(1).lower(),
                        "product_id":"0x"+pid.group(1).lower(),"transport_hint":"usb"})
        elif ven and dev:
            pci.append({**base,"vendor_id":"0x"+ven.group(1).lower(),
                        "device_id":"0x"+dev.group(1).lower(),"transport_hint":"pcie"})
    return usb,pci


def _mac_numeric_id(value: Any) -> str | None:
    raw=str(value or "").strip()
    match=re.search(r"0x([0-9a-fA-F]{4,8})",raw)
    if match: return "0x"+match.group(1).lower()
    if re.fullmatch(r"[0-9a-fA-F]{4,8}",raw): return "0x"+raw.lower()
    return None


def _mac_usb_pci() -> tuple[list[dict[str, Any]],list[dict[str, Any]]]:
    try:
        done=subprocess.run(["/usr/sbin/system_profiler","SPUSBDataType","SPPCIDataType","-json"],
            capture_output=True,text=True,timeout=15,check=False)
        if done.returncode or len(done.stdout)>1_000_000: return [],[]
        data=json.loads(done.stdout)
    except (OSError,subprocess.TimeoutExpired,json.JSONDecodeError): return [],[]
    usb=[];pci=[]
    def walk(node,kind):
        if isinstance(node,dict):
            name=node.get("_name") or node.get("name") or node.get("product_name")
            vendor=node.get("vendor_id") or node.get("vendorID")
            product=node.get("product_id") or node.get("device_id") or node.get("deviceID")
            if vendor is not None and product is not None:
                vendor_id=_mac_numeric_id(vendor); product_id=_mac_numeric_id(product)
                row={"product":str(name)[:160] if name else None,
                     "manufacturer":str(node.get("manufacturer") or "")[:120] or None,
                     "transport_hint":kind,
                     "instance_hint":hashlib.sha256(str(node.get("location_id") or (name,vendor,product)).encode()).hexdigest()[:20]}
                if vendor_id and product_id:
                    row["vendor_id"]=vendor_id
                    row["product_id" if kind=="usb" else "device_id"]=product_id
                (usb if kind=="usb" else pci).append(row)
            for key,value in node.items():
                if key=="_items" or isinstance(value,(dict,list)): walk(value,kind)
        elif isinstance(node,list):
            for value in node[:512]: walk(value,kind)
    walk(data.get("SPUSBDataType",[]),"usb")
    walk(data.get("SPPCIDataType",[]),"pcie")
    return usb[:512],pci[:512]


def _platform_bus_devices() -> tuple[list[dict[str, Any]],list[dict[str, Any]]]:
    system=platform.system().lower()
    if system=="linux": return _linux_usb_devices(),_linux_pci_devices()
    if system=="windows": return _windows_pnp_devices()
    if system=="darwin": return _mac_usb_pci()
    return [],[]


def discover(*, scan_bluetooth: bool = False, probe_video: bool = False,
             bluetooth_timeout: float = 5.0, max_video_index: int = 4) -> dict[str, Any]:
    """Return local device metadata; active probes require explicit opt-in."""
    if not 1.0 <= bluetooth_timeout <= 15.0:
        raise ValueError("bluetooth_timeout must be between 1 and 15 seconds")
    if not 0 <= max_video_index <= 16:
        raise ValueError("max_video_index must be between 0 and 16")
    usb_devices,pci_devices=_platform_bus_devices()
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
            "serial_numbers_collected": False,
            "firmware_accessed": False,
        },
        "usb_devices": usb_devices,
        "pci_devices": pci_devices,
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
        for category in ("network_interfaces", "serial_ports", "usb_devices", "pci_devices",
                         "usb_hid_devices", "audio_devices", "bluetooth_le_devices", "video_capture_devices"):
            print(f"{category}: {len(report[category])}")
            for item in report[category]:
                print("  - " + json.dumps(item, ensure_ascii=False))
        print("No device commands, pairing, writes, audio capture or video frame reads were performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
