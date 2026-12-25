"""Provider-independent protocol adapter contracts and capability catalog.

Catalog entries describe protocol families, not guaranteed support for a particular device.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Any


class DiscoveryAdapter(Protocol):
    name: str
    def discover(self) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class ProtocolDescriptor:
    name: str
    transports: tuple[str, ...]
    operations: tuple[str, ...]
    optional_dependencies: tuple[str, ...] = ()
    active_io: bool = False


PROTOCOLS: dict[str, ProtocolDescriptor] = {
    "usb": ProtocolDescriptor("USB", ("usb",), ("enumerate", "read-descriptors"), ("pyusb",)),
    "hid": ProtocolDescriptor("USB HID", ("usb",), ("enumerate", "feature-report"), ("hidapi",), True),
    "bluetooth-classic": ProtocolDescriptor("Bluetooth Classic", ("bluetooth",), ("sdp", "rfcomm"), ("PyBluez",), True),
    "ble-gatt": ProtocolDescriptor("Bluetooth LE GATT", ("ble",), ("advertise", "services", "characteristics"), ("bleak",), True),
    "mdns": ProtocolDescriptor("mDNS/DNS-SD", ("wifi", "ethernet"), ("browse", "resolve"), ("zeroconf",), True),
    "ssdp-upnp": ProtocolDescriptor("SSDP/UPnP", ("wifi", "ethernet"), ("discover", "describe"), (), True),
    "serial": ProtocolDescriptor("Serial", ("serial", "usb"), ("enumerate", "read", "write"), ("pyserial",)),
    "tcp": ProtocolDescriptor("TCP", ("wifi", "ethernet"), ("connect", "request"), ()),
    "udp": ProtocolDescriptor("UDP", ("wifi", "ethernet"), ("send", "receive"), ()),
    "http": ProtocolDescriptor("HTTP", ("wifi", "ethernet"), ("get", "post"), ("httpx",)),
    "mqtt": ProtocolDescriptor("MQTT", ("wifi", "ethernet"), ("subscribe", "publish"), ("paho-mqtt",)),
    "modbus": ProtocolDescriptor("Modbus TCP/RTU", ("ethernet", "serial"), ("read-coils", "read-registers", "write"), ("pymodbus",), True),
    "opcua": ProtocolDescriptor("OPC UA", ("ethernet",), ("browse", "read", "write", "subscribe"), ("asyncua",)),
    "scpi": ProtocolDescriptor("SCPI", ("ethernet", "serial", "usb"), ("identify", "measure", "configure"), ()),
    "can": ProtocolDescriptor("CAN", ("can", "usb"), ("receive", "transmit"), ("python-can",)),
    "osc": ProtocolDescriptor("OSC", ("wifi", "ethernet"), ("send", "receive"), ("python-osc",)),
    "artnet": ProtocolDescriptor("Art-Net", ("wifi", "ethernet"), ("discover", "dmx-output"), ()),
    "sacn": ProtocolDescriptor("sACN", ("wifi", "ethernet"), ("discover", "dmx-output"), ()),
    "midi": ProtocolDescriptor("MIDI", ("usb", "serial", "network"), ("enumerate", "input", "output"), ("mido", "python-rtmidi")),
    "snmp": ProtocolDescriptor("SNMP", ("wifi", "ethernet"), ("get", "walk", "set"), ()),
    "uvc": ProtocolDescriptor("USB Video Class", ("usb",), ("enumerate", "capture"), ("opencv-python-headless",)),
    "audio": ProtocolDescriptor("Audio I/O", ("usb", "thunderbolt", "pcie"), ("enumerate", "capture", "playback"), ("sounddevice",)),
}


class AdapterRegistry:
    def __init__(self):
        self._adapters: dict[str, DiscoveryAdapter] = {}

    def register(self, adapter: DiscoveryAdapter) -> None:
        name = getattr(adapter, "name", "")
        if not isinstance(name, str) or not name or name in self._adapters:
            raise ValueError("adapter name must be unique and non-empty")
        if not callable(getattr(adapter, "discover", None)):
            raise TypeError("adapter must implement discover()")
        self._adapters[name] = adapter

    def discover(self) -> list[dict[str, Any]]:
        results = []
        for name, adapter in sorted(self._adapters.items()):
            try:
                rows = adapter.discover()
                results.extend({"adapter": name, **row} for row in rows)
            except Exception as exc:
                results.append({"adapter": name, "status": "error",
                                "error_type": type(exc).__name__})
        return results

    @staticmethod
    def catalog() -> list[dict[str, Any]]:
        return [{"key": key, "name": item.name, "transports": list(item.transports),
                 "operations": list(item.operations),
                 "optional_dependencies": list(item.optional_dependencies),
                 "active_io": item.active_io}
                for key, item in sorted(PROTOCOLS.items())]
