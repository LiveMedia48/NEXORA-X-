"""Cross-platform technology inventory and evidence-backed compatibility registry.

Discovery is read-only. This module never loads drivers, scans networks, pairs
radios, executes vendor commands, or writes firmware/configuration.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit


class CompatibilityStatus(str, Enum):
    VERIFIED = "verified"
    UNKNOWN = "unknown"
    PARTIAL = "partial"
    EXPERIMENTAL = "experimental"
    UNSUPPORTED = "unsupported"


_ALLOWED_CATEGORIES = {
    "software", "operating-system", "hardware", "semiconductor",
    "motherboard", "protocol", "cloud", "development-platform",
    "industrial", "pro-av", "robotics", "scientific",
}
_ALLOWED_SECURITY = {"low", "moderate", "high", "safety-critical", "unknown"}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,127}$")


@dataclass(frozen=True)
class EvidenceSource:
    uri: str
    title: str = ""
    version: str = ""
    confidence: float = 0.0
    verified: bool = False
    checked_at: str = ""

    def __post_init__(self) -> None:
        parsed = urlsplit(self.uri)
        if parsed.scheme not in {"https", "http", "file"}:
            raise ValueError("Evidence source must use an explicit supported URI scheme")
        if parsed.scheme in {"https", "http"} and (not parsed.hostname or parsed.username or parsed.password):
            raise ValueError("HTTP evidence sources must have a host and no embedded credentials")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Evidence confidence must be between 0 and 1")


@dataclass(frozen=True)
class TechnologyProfile:
    profile_id: str
    manufacturer: str
    product_name: str
    category: str
    version: str = ""
    model: str = ""
    supported_protocols: tuple[str, ...] = ()
    supported_apis: tuple[str, ...] = ()
    sdk_information: tuple[str, ...] = ()
    driver_information: tuple[str, ...] = ()
    capability_manifest: dict[str, Any] = field(default_factory=dict)
    dependencies: tuple[str, ...] = ()
    compatibility_status: CompatibilityStatus = CompatibilityStatus.UNKNOWN
    security_classification: str = "unknown"
    qualification_status: str = "unqualified"
    documentation_sources: tuple[EvidenceSource, ...] = ()
    last_verification_date: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if not _ID_RE.fullmatch(self.profile_id):
            raise ValueError("profile_id must be a stable lowercase identifier")
        if not self.manufacturer.strip() or not self.product_name.strip():
            raise ValueError("manufacturer and product_name are required")
        if self.category not in _ALLOWED_CATEGORIES:
            raise ValueError("unsupported technology category")
        if self.security_classification not in _ALLOWED_SECURITY:
            raise ValueError("unsupported security classification")
        if len(self.capability_manifest) > 128:
            raise ValueError("capability manifest contains too many entries")
        if self.compatibility_status is CompatibilityStatus.VERIFIED:
            evidence_hosts = {
                urlsplit(item.uri).hostname
                for item in self.documentation_sources
                if item.verified and item.confidence >= 0.8
                and urlsplit(item.uri).scheme in {"https", "http"}
                and urlsplit(item.uri).hostname
            }
            if len(evidence_hosts) < 2 or self.qualification_status != "qualified" or not self.last_verification_date:
                raise ValueError(
                    "verified status requires verified evidence from at least two independent hosts, "
                    "qualified status and a last_verification_date"
                )


class TechnologyRegistry:
    """In-process registry; profiles are claims with evidence, not auto-verification."""

    def __init__(self) -> None:
        self._profiles: dict[str, TechnologyProfile] = {}

    def register(self, profile: TechnologyProfile) -> None:
        if profile.profile_id in self._profiles:
            raise ValueError(f"Technology profile already registered: {profile.profile_id}")
        self._profiles[profile.profile_id] = profile

    def get(self, profile_id: str) -> TechnologyProfile | None:
        return self._profiles.get(profile_id)

    def list(self, *, category: str | None = None,
             status: CompatibilityStatus | None = None) -> list[dict[str, Any]]:
        rows = []
        for item in self._profiles.values():
            if category and item.category != category:
                continue
            if status and item.compatibility_status != status:
                continue
            rows.append(self.serialize(item))
        return rows

    @staticmethod
    def serialize(profile: TechnologyProfile) -> dict[str, Any]:
        row = asdict(profile)
        row["compatibility_status"] = profile.compatibility_status.value
        row["supported_protocols"] = list(profile.supported_protocols)
        row["supported_apis"] = list(profile.supported_apis)
        row["sdk_information"] = list(profile.sdk_information)
        row["driver_information"] = list(profile.driver_information)
        row["dependencies"] = list(profile.dependencies)
        row["documentation_sources"] = [asdict(item) for item in profile.documentation_sources]
        return row


technology_registry = TechnologyRegistry()


def _read_text(path: Path, limit: int = 512) -> str | None:
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, PermissionError):
        return None
    if not value:
        return None
    return value[:limit]


def _linux_dmi() -> dict[str, str]:
    root = Path("/sys/class/dmi/id")
    fields = {
        "system_manufacturer": "sys_vendor",
        "system_model": "product_name",
        "system_version": "product_version",
        "board_manufacturer": "board_vendor",
        "board_model": "board_name",
        "board_version": "board_version",
        "bios_vendor": "bios_vendor",
        "bios_version": "bios_version",
        "bios_date": "bios_date",
    }
    return {key: value for key, name in fields.items()
            if (value := _read_text(root / name)) is not None}


def _linux_pci_devices(limit: int = 512) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    root = Path("/sys/bus/pci/devices")
    try:
        paths = sorted(root.iterdir())[:limit]
    except OSError:
        return rows
    for path in paths:
        row: dict[str, str] = {"address": path.name}
        for key, filename in (("vendor_id", "vendor"), ("device_id", "device"),
                              ("class_code", "class"), ("subsystem_vendor_id", "subsystem_vendor"),
                              ("subsystem_device_id", "subsystem_device")):
            value = _read_text(path / filename, 32)
            if value:
                row[key] = value
        try:
            row["driver"] = (path / "driver").resolve(strict=True).name
        except OSError:
            pass
        rows.append(row)
    return rows


def _linux_usb_devices(limit: int = 512) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    root = Path("/sys/bus/usb/devices")
    try:
        paths = sorted(root.iterdir())[:limit]
    except OSError:
        return rows
    for path in paths:
        vendor = _read_text(path / "idVendor", 16)
        product = _read_text(path / "idProduct", 16)
        if not vendor or not product:
            continue
        row = {"bus_path": path.name, "vendor_id": vendor, "product_id": product}
        for key, filename in (("manufacturer", "manufacturer"),
                              ("product", "product"), ("device_version", "bcdDevice")):
            value = _read_text(path / filename)
            if value:
                row[key] = value
        rows.append(row)
    return rows


def _windows_cim() -> dict[str, Any]:
    """Read a fixed, non-user-controlled CIM query; never invoke arbitrary commands."""
    script = (
        "$ErrorActionPreference='Stop'; "
        "$c=Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model; "
        "$b=Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,Version; "
        "$p=Get-CimInstance Win32_Processor | Select-Object -First 1 Name,Manufacturer,Architecture; "
        "$o=Get-CimInstance Win32_BIOS | Select-Object Manufacturer,SMBIOSBIOSVersion,ReleaseDate; "
        "[pscustomobject]@{system=$c;board=$b;cpu=$p;bios=$o} | ConvertTo-Json -Depth 4 -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=8, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0 or len(completed.stdout) > 32768:
            return {}
        data = json.loads(completed.stdout)
        return data if isinstance(data, dict) else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {}




def _windows_pnp_devices(limit: int = 512) -> list[dict[str, str]]:
    """Read sanitized PCI/USB PnP identifiers without returning raw PnP IDs."""
    script = (
        "$ErrorActionPreference='Stop'; "
        "Get-CimInstance Win32_PnPEntity | "
        "Where-Object { $_.PNPDeviceID -match '^(USB|PCI)\\\\' } | "
        "Select-Object -First 512 Name,Manufacturer,PNPClass,Status,"
        "@{Name='Bus';Expression={if ($_.PNPDeviceID -like 'USB*') {'USB'} else {'PCI'}}},"
        "@{Name='VendorId';Expression={if ($_.PNPDeviceID -match '(?:VEN|VID)_([0-9A-F]{4})') {$Matches[1]}}},"
        "@{Name='DeviceId';Expression={if ($_.PNPDeviceID -match '(?:DEV|PID)_([0-9A-F]{4})') {$Matches[1]}}},"
        "@{Name='SubsystemId';Expression={if ($_.PNPDeviceID -match 'SUBSYS_([0-9A-F]{8})') {$Matches[1]}}} | "
        "ConvertTo-Json -Depth 3 -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=12, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0 or len(completed.stdout) > 262144:
            return []
        data = json.loads(completed.stdout)
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return []
        rows = []
        for item in data[:limit]:
            if not isinstance(item, dict):
                continue
            row = {
                "bus": str(item.get("Bus", ""))[:8],
                "name": str(item.get("Name", ""))[:256],
                "manufacturer": str(item.get("Manufacturer", ""))[:128],
                "class": str(item.get("PNPClass", ""))[:64],
                "status": str(item.get("Status", ""))[:32],
            }
            for key, source in (("vendor_id", "VendorId"), ("device_id", "DeviceId"),
                                ("subsystem_id", "SubsystemId")):
                value = item.get(source)
                if value:
                    row[key] = str(value)[:16]
            rows.append(row)
        return rows
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []


def _mac_device_inventory() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Use System Profiler with a strict field allow-list; serial numbers are omitted."""
    try:
        completed = subprocess.run(
            ["/usr/sbin/system_profiler", "SPUSBDataType", "SPPCIDataType", "-json"],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if completed.returncode != 0 or len(completed.stdout) > 262144:
            return [], []
        data = json.loads(completed.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return [], []

    usb: list[dict[str, str]] = []
    pci: list[dict[str, str]] = []

    def walk(value: Any, bus: str) -> None:
        if isinstance(value, dict):
            if any(key in value for key in ("vendor_id", "product_id", "device_id")):
                row = {"bus": bus}
                for key in ("_name", "vendor_id", "product_id", "device_id",
                            "manufacturer", "bcd_device", "speed"):
                    item = value.get(key)
                    if isinstance(item, (str, int, float)):
                        row[key] = str(item)[:256]
                (usb if bus == "USB" else pci).append(row)
            for child in value.values():
                walk(child, bus)
        elif isinstance(value, list):
            for child in value:
                walk(child, bus)

    walk(data.get("SPUSBDataType", []), "USB")
    walk(data.get("SPPCIDataType", []), "PCI")
    return usb[:512], pci[:512]


def _mac_hardware() -> dict[str, Any]:
    try:
        completed = subprocess.run(
            ["/usr/sbin/system_profiler", "SPHardwareDataType", "-json"],
            capture_output=True, text=True, timeout=8, check=False,
        )
        if completed.returncode != 0 or len(completed.stdout) > 32768:
            return {}
        data = json.loads(completed.stdout)
        rows = data.get("SPHardwareDataType", [])
        return rows[0] if rows and isinstance(rows[0], dict) else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {}


def collect_platform_inventory() -> dict[str, Any]:
    """Collect bounded local platform metadata; no active device/network probing."""
    system = platform.system().lower()
    result: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "collection_mode": "read_only_local_metadata",
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version()[:256],
            "machine_architecture": platform.machine(),
            "python_implementation": platform.python_implementation(),
            "python_version": platform.python_version(),
            "logical_cpu_count": os.cpu_count(),
            "cpu_description": platform.processor()[:256],
        },
        "motherboard": {},
        "processor": {},
        "bios_uefi": {},
        "pci_devices": [],
        "usb_devices": [],
        "limitations": [],
        "safety": {
            "commands_sent": False, "network_scanned": False,
            "devices_paired": False, "writes_performed": False,
            "firmware_accessed": False, "serial_numbers_collected": False,
        },
    }
    if system == "linux":
        dmi = _linux_dmi()
        result["motherboard"] = {
            key: value for key, value in dmi.items()
            if key.startswith(("system_", "board_"))
        }
        result["bios_uefi"] = {
            key: value for key, value in dmi.items() if key.startswith("bios_")
        }
        result["pci_devices"] = _linux_pci_devices()
        result["usb_devices"] = _linux_usb_devices()
        result["limitations"].append(
            "CPU model detail may be unavailable; internal chipset registers and firmware state are not read."
        )
    elif system == "windows":
        cim = _windows_cim()
        result["motherboard"] = {"system": cim.get("system"), "board": cim.get("board")}
        result["processor"] = cim.get("cpu") or {}
        result["bios_uefi"] = cim.get("bios") or {}
        pnp = _windows_pnp_devices()
        result["pci_devices"] = [item for item in pnp if item.get("bus") == "PCI"]
        result["usb_devices"] = [item for item in pnp if item.get("bus") == "USB"]
        result["limitations"].append(
            "PnP identifiers are read-only metadata; raw device instance IDs, serials, "
            "arbitrary chipset registers and firmware controls are not exposed."
        )
    elif system == "darwin":
        result["processor"] = _mac_hardware()
        result["usb_devices"], result["pci_devices"] = _mac_device_inventory()
        result["limitations"].append(
            "System Profiler metadata does not expose arbitrary chip registers or firmware controls."
        )
    else:
        result["limitations"].append("This operating system has no native collector yet.")
    return result


def profile_from_manifest(data: dict[str, Any]) -> TechnologyProfile:
    """Parse a JSON-compatible plugin manifest without executing plugin code."""
    if not isinstance(data, dict):
        raise ValueError("technology manifest must be an object")
    allowed = {field for field in TechnologyProfile.__dataclass_fields__}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError("unknown manifest fields: " + ", ".join(sorted(unknown)[:20]))
    payload = dict(data)
    payload["compatibility_status"] = CompatibilityStatus(
        payload.get("compatibility_status", CompatibilityStatus.UNKNOWN))
    payload["documentation_sources"] = tuple(
        source if isinstance(source, EvidenceSource) else EvidenceSource(**source)
        for source in payload.get("documentation_sources", ())
    )
    for name in ("supported_protocols", "supported_apis", "sdk_information",
                 "driver_information", "dependencies"):
        payload[name] = tuple(payload.get(name, ()))
    return TechnologyProfile(**payload)
