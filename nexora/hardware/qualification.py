"""Hardware qualification harness.

The default mode validates operator configuration only and never opens transports.
--connect performs only each driver's declared health probe; it never writes,
publishes, sends MIDI/DMX/OSC, or executes vendor operations.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from typing import Any

from nexora.hardware import drivers


_NON_PROBEABLE = {"artnet", "sacn", "osc-udp", "udp-json"}


def build_report(connect: bool = False) -> dict[str, Any]:
    """Build a safe qualification report for all configured devices."""
    devices = drivers.configured_devices()
    results: list[dict[str, Any]] = []
    for device in devices:
        row: dict[str, Any] = {
            "device_id": device.device_id,
            "workspace_id": device.workspace_id,
            "domain": device.domain,
            "driver": device.driver,
            "enabled": device.enabled,
            "configuration": "valid" if device.enabled else "disabled",
            "probe": "not_requested" if device.enabled else "disabled",
            "hardware_connected": None,
            "capabilities": (drivers.device_capabilities(device.device_id)["capabilities"] if device.enabled else None),
            "manual_checks": [
                "Confirm manufacturer model, firmware and protocol revision.",
                "Verify wiring, power, grounding, network segmentation and physical safety interlocks.",
                "Confirm device-specific limits and allow-lists against the manufacturer's manual.",
                "Perform a supervised hardware-in-the-loop acceptance test before production use.",
            ],
        }
        if not device.enabled or not connect:
            results.append(row)
            continue
        if device.driver in _NON_PROBEABLE:
            row["probe"] = "not_supported"
            row["probe_note"] = (
                "This output-only UDP protocol has no safe delivery acknowledgement; "
                "use a separate monitored receiver or loopback fixture."
            )
            results.append(row)
            continue
        try:
            health = drivers.device_health(device.device_id)
            details = health.get("result", {})
            row["probe"] = "passed" if details.get("reachable") is True else "failed"
            row["hardware_connected"] = bool(health.get("hardware_connected"))
            row["probe_details"] = {
                key: value for key, value in details.items()
                if key not in {"endpoint", "token", "password", "secret", "credential"}
            }
        except Exception as exc:
            # Driver exceptions are already sanitized by the driver boundary.
            row["probe"] = "failed"
            row["probe_error"] = str(exc)[:240]
        results.append(row)

    counts = {
        "configured": len(results),
        "probe_passed": sum(item["probe"] == "passed" for item in results),
        "probe_failed": sum(item["probe"] == "failed" for item in results),
        "probe_not_supported": sum(item["probe"] == "not_supported" for item in results),
        "probe_not_requested": sum(item["probe"] == "not_requested" for item in results),
        "probe_disabled": sum(item["probe"] == "disabled" for item in results),
    }
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_connection_probe" if connect else "configuration_only",
        "safety": {
            "writes_performed": False,
            "commands_sent": False,
            "outputs_activated": False,
            "physical_interlocks_verified": False,
            "note": "A passing probe is not a hardware certification or production acceptance.",
        },
        "summary": counts,
        "devices": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nexora-hardware-qualify",
        description="Validate configured equipment and optionally run read-only health probes.",
    )
    parser.add_argument(
        "--connect", action="store_true",
        help="open configured transports for read-only health probes; never issue writes",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    try:
        report = build_report(connect=args.connect)
    except (RuntimeError, ValueError) as exc:
        print(f"Hardware qualification configuration error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        summary = report["summary"]
        print(f"NEXORA-X hardware qualification: {report['mode']}")
        print(
            f"Configured: {summary['configured']} | "
            f"Probe passed: {summary['probe_passed']} | "
            f"Probe failed: {summary['probe_failed']} | "
            f"Manual/unsupported: {summary['probe_not_supported'] + summary['probe_not_requested']}"
        )
        for item in report["devices"]:
            print(
                f"- {item['device_id']} [{item['domain']}/{item['driver']}]: "
                f"{item['probe']}"
            )
        print("No physical writes or output activation were performed.")
    return 1 if report["summary"]["probe_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
