import pytest

from nexora.technology.interoperability import (
    CompatibilityStatus,
    EvidenceSource,
    TechnologyProfile,
    TechnologyRegistry,
    collect_platform_inventory,
    profile_from_manifest,
)


def profile(**overrides):
    values = {
        "profile_id": "vendor.product.api",
        "manufacturer": "Example Vendor",
        "product_name": "Example Product",
        "category": "hardware",
        "supported_protocols": ("usb", "pcie"),
        "compatibility_status": CompatibilityStatus.EXPERIMENTAL,
        "capability_manifest": {"read": True, "write": False},
    }
    values.update(overrides)
    return TechnologyProfile(**values)


def test_registry_register_filter_and_duplicate_protection():
    registry = TechnologyRegistry()
    item = profile()
    registry.register(item)
    assert registry.get(item.profile_id) == item
    assert registry.list(category="hardware")[0]["profile_id"] == item.profile_id
    assert registry.list(status=CompatibilityStatus.VERIFIED) == []
    with pytest.raises(ValueError, match="already registered"):
        registry.register(item)


def test_profile_rejects_unverified_status_or_invalid_security_values():
    with pytest.raises(ValueError, match="category"):
        profile(category="made-up")
    with pytest.raises(ValueError, match="security"):
        profile(security_classification="root")


def test_evidence_source_requires_supported_uri_and_bounded_confidence():
    with pytest.raises(ValueError, match="URI"):
        EvidenceSource(uri="javascript:alert(1)")
    with pytest.raises(ValueError, match="confidence"):
        EvidenceSource(uri="https://vendor.example/docs", confidence=1.1)


def test_manifest_parser_rejects_unknown_fields_and_normalizes_status():
    parsed = profile_from_manifest({
        "profile_id": "future.quantum.qpu",
        "manufacturer": "Future Vendor",
        "product_name": "QPU",
        "category": "semiconductor",
        "compatibility_status": "experimental",
        "supported_protocols": ["future-interconnect"],
    })
    assert parsed.compatibility_status is CompatibilityStatus.EXPERIMENTAL
    assert parsed.supported_protocols == ("future-interconnect",)
    with pytest.raises(ValueError, match="unknown manifest"):
        profile_from_manifest({"profile_id": "x", "unexpected": True})


def test_inventory_is_read_only_and_has_explicit_boundaries(monkeypatch):
    monkeypatch.setattr("nexora.technology.interoperability.platform.system", lambda: "Plan9")
    result = collect_platform_inventory()
    assert result["collection_mode"] == "read_only_local_metadata"
    assert result["safety"]["network_scanned"] is False
    assert result["safety"]["writes_performed"] is False
    assert result["safety"]["serial_numbers_collected"] is False
    assert result["limitations"]


def test_profile_registration_api_is_admin_only_and_audited(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from nexora.api import interoperability as api
    from nexora.api.interoperability import TechnologyProfileInput

    registry = TechnologyRegistry()
    monkeypatch.setattr(api, "technology_registry", registry)
    events = []
    monkeypatch.setattr(api.audit_log, "record", lambda *args, **kwargs: events.append((args, kwargs)))
    payload = TechnologyProfileInput(manifest={
        "profile_id": "vendor.device.sdk",
        "manufacturer": "Vendor",
        "product_name": "Device SDK",
        "category": "development-platform",
        "compatibility_status": "partial",
        "documentation_sources": [{
            "uri": "https://vendor.example/docs",
            "version": "1.0",
            "confidence": 0.8,
            "verified": True,
        }],
    })
    admin_request = SimpleNamespace(state=SimpleNamespace(
        principal={"role": "admin", "user_id": "admin-1"}
    ))
    result = api.register_technology_profile(payload, admin_request)
    assert result["compatibility_status"] == "partial"
    assert len(events) == 1
    assert registry.get("vendor.device.sdk") is not None

    viewer_request = SimpleNamespace(state=SimpleNamespace(
        principal={"role": "viewer", "user_id": "viewer-1"}
    ))
    with pytest.raises(HTTPException) as error:
        api.register_technology_profile(payload, viewer_request)
    assert error.value.status_code == 403



def test_unknown_is_the_safe_default_for_unclassified_profiles():
    item = profile_from_manifest({
        "profile_id": "unknown.vendor.device",
        "manufacturer": "Unidentified",
        "product_name": "Unclassified device",
        "category": "hardware",
    })
    assert item.compatibility_status is CompatibilityStatus.UNKNOWN


def test_verified_profile_requires_reviewed_evidence_and_qualification():
    with pytest.raises(ValueError, match="verified status requires"):
        profile(compatibility_status=CompatibilityStatus.VERIFIED)
    item = profile(
        compatibility_status=CompatibilityStatus.VERIFIED,
        qualification_status="qualified",
        last_verification_date="2026-12-26",
        documentation_sources=(EvidenceSource(
            uri="https://vendor.example/manual",
            confidence=0.95,
            verified=True,
        ),),
    )
    assert item.compatibility_status is CompatibilityStatus.VERIFIED


def test_local_discovery_active_probes_require_admin(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from nexora.api import interoperability as api

    viewer = SimpleNamespace(state=SimpleNamespace(
        principal={"role": "viewer", "user_id": "viewer-1"}
    ))
    with pytest.raises(HTTPException) as error:
        api.discover_local_devices(viewer, scan_bluetooth=True)
    assert error.value.status_code == 403

    monkeypatch.setattr(api, "discover_local_hardware", lambda **kwargs: {
        "mode": "local_metadata_only", "safety": {"writes_performed": False}
    })
    result = api.discover_local_devices(viewer)
    assert result["safety"]["writes_performed"] is False



def test_network_service_discovery_is_admin_only(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from nexora.api import interoperability as api

    viewer = SimpleNamespace(state=SimpleNamespace(
        principal={"role": "viewer", "user_id": "viewer-1"}
    ))
    with pytest.raises(HTTPException) as error:
        api.discover_local_devices(viewer, scan_network_services=True)
    assert error.value.status_code == 403

    captured = {}
    monkeypatch.setattr(api, "discover_local_hardware", lambda **kwargs: captured.update(kwargs) or {
        "network_services": {"mdns_dns_sd": [], "ssdp_upnp": []}
    })
    admin = SimpleNamespace(state=SimpleNamespace(
        principal={"role": "admin", "user_id": "admin-1"}
    ))
    result = api.discover_local_devices(admin, scan_network_services=True)
    assert result["network_services"]["mdns_dns_sd"] == []
    assert captured["scan_network_services"] is True
