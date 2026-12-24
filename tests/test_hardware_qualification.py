import json

from nexora.hardware import qualification


def test_configuration_report_never_opens_hardware(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "amp-rack", "domain": "pro-av", "driver": "scpi-tcp",
         "endpoint": "192.0.2.10", "port": 5025}
    ]))

    def forbidden(*args, **kwargs):
        raise AssertionError("configuration-only mode must not probe hardware")

    monkeypatch.setattr(qualification.drivers, "device_health", forbidden)
    report = qualification.build_report(connect=False)

    assert report["mode"] == "configuration_only"
    assert report["summary"]["configured"] == 1
    assert report["devices"][0]["probe"] == "not_requested"
    assert report["safety"]["writes_performed"] is False
    assert report["safety"]["outputs_activated"] is False


def test_connect_mode_uses_only_health_probe(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "meter", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.11", "port": 5025}
    ]))
    calls = []

    def health(device_id):
        calls.append(device_id)
        return {"device_id": device_id, "hardware_connected": True,
                "result": {"reachable": True, "protocol": "SCPI/TCP"}}

    def forbidden_write(*args, **kwargs):
        raise AssertionError("qualification must never execute a device operation")

    monkeypatch.setattr(qualification.drivers, "device_health", health)
    monkeypatch.setattr(qualification.drivers, "execute_device", forbidden_write)
    report = qualification.build_report(connect=True)

    assert calls == ["meter"]
    assert report["devices"][0]["probe"] == "passed"
    assert report["devices"][0]["hardware_connected"] is True
    assert report["safety"]["writes_performed"] is False


def test_output_only_protocols_are_marked_not_probeable(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "lighting", "domain": "pro-av", "driver": "artnet",
         "endpoint": "192.0.2.12",
         "settings": {"universe_allowlist": [0]}}
    ]))

    def forbidden(*args, **kwargs):
        raise AssertionError("output-only protocol must not be transmitted by a health probe")

    monkeypatch.setattr(qualification.drivers, "device_health", forbidden)
    report = qualification.build_report(connect=True)

    assert report["devices"][0]["probe"] == "not_supported"
    assert report["summary"]["probe_not_supported"] == 1


def test_disabled_device_is_not_probed_or_capability_loaded(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "disabled-meter", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.10", "port": 5025, "enabled": False}
    ]))
    def forbidden(*args, **kwargs):
        raise AssertionError("disabled devices must not be loaded or probed")
    monkeypatch.setattr(qualification.drivers, "device_health", forbidden)
    monkeypatch.setattr(qualification.drivers, "device_capabilities", forbidden)
    report = qualification.build_report(connect=True)
    assert report["devices"][0]["probe"] == "disabled"
    assert report["devices"][0]["capabilities"] is None
    assert report["summary"]["probe_disabled"] == 1
