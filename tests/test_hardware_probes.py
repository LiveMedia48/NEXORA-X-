import pytest

from nexora.hardware.intelligence import probes


def test_ssdp_timeout_is_bounded():
    with pytest.raises(ValueError):
        probes.discover_ssdp(10)


def test_mdns_timeout_is_bounded():
    with pytest.raises(ValueError):
        probes.discover_mdns(0)


def test_ble_gatt_requires_address_and_bounded_timeout():
    import asyncio
    with pytest.raises(ValueError):
        asyncio.run(probes.discover_ble_gatt(""))
    with pytest.raises(ValueError):
        asyncio.run(probes.discover_ble_gatt("AA:BB:CC:DD:EE:FF", 30))


def test_usb_probe_returns_empty_when_optional_dependency_missing(monkeypatch):
    import builtins
    real_import = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name.startswith("usb"):
            raise ImportError("mock missing pyusb")
        return real_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guarded)
    assert probes.discover_usb_descriptors() == []
