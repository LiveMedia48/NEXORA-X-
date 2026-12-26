"""Explicit, bounded, read-only extended discovery probes."""
from __future__ import annotations

import asyncio
import socket
from typing import Any


def discover_usb_descriptors() -> list[dict[str, Any]]:
    try:
        import usb.core
    except ImportError:
        return []
    rows = []
    for device in usb.core.find(find_all=True) or []:
        rows.append({
            "transport": "usb", "vid": f"0x{device.idVendor:04x}",
            "pid": f"0x{device.idProduct:04x}",
            "manufacturer": None, "product": None,
            "bus": getattr(device, "bus", None),
            "address": getattr(device, "address", None),
            "bcd_device": getattr(device, "bcdDevice", None),
            "note": "Descriptor enumeration only; no kernel driver detach or device I/O.",
        })
    return rows


def discover_mdns(timeout_seconds: float = 2.0) -> list[dict[str, Any]]:
    if not 0.5 <= timeout_seconds <= 5:
        raise ValueError("mDNS timeout must be between 0.5 and 5 seconds")
    try:
        from zeroconf import Zeroconf, ServiceBrowser, ServiceListener
    except ImportError:
        return []

    class Listener(ServiceListener):
        def __init__(self):
            self.rows: list[dict[str, Any]] = []
        def add_service(self, zc, service_type, name):
            info = zc.get_service_info(service_type, name, timeout=500)
            if info:
                self.rows.append({"service_type": service_type, "name": name,
                                  "server": info.server,
                                  "port": info.port,
                                  "addresses": [socket.inet_ntop(socket.AF_INET if len(item) == 4 else socket.AF_INET6, item)
                                                for item in info.addresses]})
        def update_service(self, zc, service_type, name):
            return None
        def remove_service(self, zc, service_type, name):
            return None

    zc = Zeroconf()
    listener = Listener()
    browsers = [ServiceBrowser(zc, kind, listener) for kind in
                ("_services._dns-sd._udp.local.", "_http._tcp.local.",
                 "_https._tcp.local.", "_osc._udp.local.", "_midi._udp.local.")]
    try:
        import time
        time.sleep(timeout_seconds)
        return listener.rows[:200]
    finally:
        for browser in browsers:
            browser.cancel()
        zc.close()


def discover_ssdp(timeout_seconds: float = 2.0) -> list[dict[str, Any]]:
    if not 0.5 <= timeout_seconds <= 5:
        raise ValueError("SSDP timeout must be between 0.5 and 5 seconds")
    message = ("M-SEARCH * HTTP/1.1\r\n"
               "HOST: 239.255.255.250:1900\r\n"
               'MAN: "ssdp:discover"\r\n'
               "MX: 1\r\n"
               "ST: ssdp:all\r\n\r\n").encode("ascii")
    rows = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.settimeout(timeout_seconds)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.bind(("", 0))
        sock.sendto(message, ("239.255.255.250", 1900))
        while len(rows) < 100:
            try:
                data, peer = sock.recvfrom(8192)
            except socket.timeout:
                break
            headers = {}
            for line in data.decode("utf-8", errors="replace").splitlines()[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().casefold()] = value.strip()
            rows.append({"address": peer[0], "location": headers.get("location"),
                         "server": headers.get("server"), "usn": headers.get("usn"),
                         "st": headers.get("st"),
                         "note": "SSDP discovery response only; LOCATION URL is not fetched."})
    return rows


async def discover_ble_gatt(address: str, timeout_seconds: float = 8.0) -> dict[str, Any]:
    if not 1.0 <= timeout_seconds <= 15:
        raise ValueError("BLE GATT timeout must be between 1 and 15 seconds")
    if not isinstance(address, str) or len(address) > 64 or not address.strip():
        raise ValueError("BLE address is required")
    try:
        from bleak import BleakClient
    except ImportError:
        return {"status": "dependency_missing", "required_dependency": "bleak"}
    try:
        async with BleakClient(address.strip(), timeout=timeout_seconds) as client:
            services = await client.get_services()
            return {"status": "connected_read_only", "address": address,
                    "services": [{"uuid": service.uuid, "description": service.description,
                                  "characteristics": [{"uuid": char.uuid,
                                                       "description": char.description,
                                                       "properties": list(char.properties)}
                                                      for char in service.characteristics]}
                                 for service in services]}
    except Exception as exc:
        return {"status": "probe_failed", "error_type": type(exc).__name__,
                "note": "No characteristic values were read and no writes were sent."}
