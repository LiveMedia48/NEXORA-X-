from nexora.hardware import discovery


def test_discovery_default_is_metadata_only(monkeypatch):
    monkeypatch.setattr(discovery, "_platform_bus_devices", lambda: ([], []))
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


def test_linux_usb_inventory_omits_serial_value(tmp_path):
    root=tmp_path/"usb";device=root/"1-1";device.mkdir(parents=True)
    (device/"idVendor").write_text("1234");(device/"idProduct").write_text("5678")
    (device/"manufacturer").write_text("Example");(device/"product").write_text("Sensor")
    (device/"serial").write_text("DO_NOT_EXPORT_THIS")
    rows=discovery._linux_usb_devices(root)
    assert rows[0]["vendor_id"]=="0x1234"
    assert rows[0]["serial_number_present"] is True
    assert "serial" not in rows[0] and "DO_NOT_EXPORT_THIS" not in str(rows[0])


def test_linux_pci_inventory_reads_ids_without_firmware_or_serial(tmp_path):
    root=tmp_path/"pci";device=root/"0000:00:01.0";device.mkdir(parents=True)
    (device/"vendor").write_text("0x8086");(device/"device").write_text("0x1234")
    (device/"class").write_text("0x030000")
    rows=discovery._linux_pci_devices(root)
    assert rows[0]["vendor_id"]=="0x8086"
    assert rows[0]["device_id"]=="0x1234"
    assert "serial" not in rows[0]


def test_windows_pnp_parser_hashes_instance_ids_and_extracts_usb_pci(monkeypatch):
    import json
    from types import SimpleNamespace
    payload=[
      {"Class":"USB","FriendlyName":"Example USB","Status":"OK","InstanceId":"USB\\VID_1234&PID_5678\\SERIAL123","HardwareIds":["USB\\VID_1234&PID_5678"]},
      {"Class":"System","FriendlyName":"PCI Device","Status":"OK","InstanceId":"PCI\\VEN_8086&DEV_1234\\INSTANCE","HardwareIds":["PCI\\VEN_8086&DEV_1234"]}
    ]
    monkeypatch.setattr(discovery.platform,"system",lambda:"Windows")
    monkeypatch.setattr(discovery.subprocess,"run",lambda *a,**k:SimpleNamespace(returncode=0,stdout=json.dumps(payload)))
    usb,pci=discovery._windows_pnp_devices()
    assert usb[0]["vendor_id"]=="0x1234" and usb[0]["product_id"]=="0x5678"
    assert pci[0]["vendor_id"]=="0x8086" and pci[0]["device_id"]=="0x1234"
    assert "SERIAL123" not in str(usb) and "INSTANCE" not in str(pci)


def test_macos_system_profiler_ids_are_normalized_and_serials_are_not_exported(monkeypatch):
    import json
    from types import SimpleNamespace
    payload={"SPUSBDataType":[{"_name":"USB Bus","_items":[
        {"_name":"Example Sensor","manufacturer":"Example","vendor_id":"Example Inc. (0x1234)",
         "product_id":"Sensor (0x5678)","serial_num":"PRIVATE-SERIAL","location_id":"0x001"}]}],
        "SPPCIDataType":[{"_name":"PCI Bus","_items":[
        {"_name":"Example PCI","manufacturer":"Example","vendor_id":"Intel","device_id":"Accelerator",
         "serial_num":"PRIVATE-PCI","location_id":"0x002"}]}]}
    monkeypatch.setattr(discovery.subprocess,"run",lambda *a,**k:SimpleNamespace(returncode=0,stdout=json.dumps(payload)))
    usb,pci=discovery._mac_usb_pci()
    assert usb[0]["vendor_id"]=="0x1234" and usb[0]["product_id"]=="0x5678"
    assert "vendor_id" not in pci[0] and "device_id" not in pci[0]
    assert "PRIVATE-SERIAL" not in str(usb) and "PRIVATE-PCI" not in str(pci)
