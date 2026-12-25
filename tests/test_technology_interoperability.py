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
