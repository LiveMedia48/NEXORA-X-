from nexora.technology.interoperability import (
    CompatibilityStatus,
    TechnologyProfile,
    profile_from_manifest,
)


def test_unclassified_technology_profile_defaults_to_unknown():
    profile = TechnologyProfile(
        profile_id="unknown.vendor.device",
        manufacturer="Unidentified",
        product_name="Unclassified device",
        category="hardware",
    )
    assert profile.compatibility_status is CompatibilityStatus.UNKNOWN


def test_manifest_without_compatibility_claim_defaults_to_unknown():
    profile = profile_from_manifest({
        "profile_id": "future.vendor.interface",
        "manufacturer": "Unidentified",
        "product_name": "Future interface",
        "category": "protocol",
    })
    assert profile.compatibility_status is CompatibilityStatus.UNKNOWN


def test_explicit_experimental_manifest_status_is_preserved():
    profile = profile_from_manifest({
        "profile_id": "vendor.experimental.interface",
        "manufacturer": "Example",
        "product_name": "Experimental interface",
        "category": "protocol",
        "compatibility_status": "experimental",
    })
    assert profile.compatibility_status is CompatibilityStatus.EXPERIMENTAL
