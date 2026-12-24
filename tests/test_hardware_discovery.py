from nexora.hardware import discovery


def test_discovery_default_is_metadata_only(monkeypatch):
    monkeypatch.setattr(discovery, "_network_interfaces", lambda: [{"name": "eth0"}])
    monkeypatch.setattr(discovery, "_serial_devices", lambda: [])
    monkeypatch.setattr(discovery, "_hid_devices", lambda: [])
    monkeypatch.setattr(discovery, "_audio_devices", lambda: [])
    monkeypatch.setattr(discovery, "_ble_devices", lambda timeout: (_ for _ in ()).throw(AssertionError("BLE scan must be opt-in")))
    monkeypatch.setattr(discovery, "_video_devices", lambda count: (_ for _ in ()).throw(AssertionError("video probe must be opt-in")))
    result = discovery.discover()
    assert result["mode"] == "local_metadata_only"
    assert result["network_interfaces"] == [{"name": "eth0"}]
    assert result["safety"]["commands_sent"] is False
    assert result["safety"]["audio_captured"] is False
    assert result["safety"]["video_frames_read"] is False


def test_discovery_active_probes_are_explicit(monkeypatch):
    monkeypatch.setattr(discovery, "_network_interfaces", lambda: [])
    monkeypatch.setattr(discovery, "_serial_devices", lambda: [])
    monkeypatch.setattr(discovery, "_hid_devices", lambda: [])
    monkeypatch.setattr(discovery, "_audio_devices", lambda: [])
    async def fake_ble(timeout):
        assert timeout == 3.0
        return [{"address": "AA:BB:CC:DD:EE:FF"}]
    monkeypatch.setattr(discovery, "_ble_devices", fake_ble)
    monkeypatch.setattr(discovery, "_video_devices", lambda count: [{"index": 0}])
    result = discovery.discover(scan_bluetooth=True, probe_video=True,
                                bluetooth_timeout=3.0, max_video_index=0)
    assert result["mode"] == "active_optional_probes"
    assert len(result["bluetooth_le_devices"]) == 1
    assert len(result["video_capture_devices"]) == 1


def test_discovery_rejects_unbounded_probe_settings():
    import pytest
    with pytest.raises(ValueError, match="bluetooth_timeout"):
        discovery.discover(bluetooth_timeout=30)
    with pytest.raises(ValueError, match="max_video_index"):
        discovery.discover(probe_video=True, max_video_index=100)
