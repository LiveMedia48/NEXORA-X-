import pytest

from nexora.hardware.intelligence.adapters import AdapterRegistry, PROTOCOLS
from nexora.hardware.intelligence.engine import HardwareIntelligenceEngine, identify_device
from nexora.hardware.intelligence.engineering import create_driver_proposal
from nexora.hardware.intelligence.knowledge import HardwareKnowledgeBase
from nexora.hardware.intelligence.models import DeviceObservation, Evidence
from nexora.hardware.intelligence.research import build_vendor_research_plan


def test_unknown_hardware_is_not_guessed():
    profile = identify_device(DeviceObservation("usb", {"vid": "0xffff", "pid": "0xeeee"}))
    assert profile.identification_status == "unknown"
    assert profile.manufacturer is None and profile.model is None
    assert 0 < profile.confidence < 0.5


def test_exact_match_requires_strong_corroborated_evidence():
    known = [{"identifiers": {"vid_pid": "1234:5678"},
              "manufacturer": "Example", "brand": "Example", "model": "Box 1",
              "category": "audio-interface", "identification_status": "verified"}]
    observation = DeviceObservation("usb", {"vid": "0x1234", "pid": "0x5678"})
    profile = identify_device(observation, known)
    assert profile.identification_status == "identified"
    assert profile.model == "Box 1"
    assert profile.confidence == 1


def test_unverified_catalog_entry_is_never_used_for_identification():
    known = [{"identifiers": {"vid_pid": "1234:5678"},
              "manufacturer": "Example", "model": "Box 1", "category": "other",
              "identification_status": "catalog_candidate"}]
    observation = DeviceObservation("usb", {"vid": "0x1234", "pid": "0x5678"})
    assert identify_device(observation, known).identification_status == "unknown"


def test_low_confidence_candidate_remains_unknown():
    known = [{"identifiers": {"vid_pid": "1234:5678"},
              "manufacturer": "Example", "model": "Box 1", "category": "other", "identification_status": "verified"}]
    observation = DeviceObservation("usb", {"vid": "0x1234", "pid": "0x5678"},
                                   evidence=[Evidence("manual", "model", "Other", .9)])
    profile = identify_device(observation, known)
    assert profile.identification_status == "unknown"


def test_knowledge_base_atomic_persistence_and_verification(tmp_path):
    kb = HardwareKnowledgeBase(tmp_path / "profiles.json")
    profile = kb.register_catalog_candidate(
        manufacturer="Example", model="Model A", category="sensor",
        identifiers={"vid": "0x1234", "pid": "0x5678"},
        source_url="https://vendor.example/support/model-a",
        source_title="Official Model A manual",
    )
    assert profile["identification_status"] == "catalog_candidate"
    verified = kb.verify(profile["profile_id"], operator="tester", evidence_note="checked label and manual")
    assert verified["identification_status"] == "verified"
    reloaded = HardwareKnowledgeBase(tmp_path / "profiles.json")
    assert reloaded.get(profile["profile_id"])["verification"][0]["operator"] == "tester"


def test_verified_vendor_catalog_entry_identifies_matching_usb_vid_pid(tmp_path):
    kb = HardwareKnowledgeBase(tmp_path / "catalog.json")
    candidate = kb.register_catalog_candidate(
        manufacturer="Example", model="Interface 2", category="audio-interface",
        identifiers={"vid": "1234", "pid": "5678"},
        source_url="https://vendor.example/interface-2/manual",
        source_title="Interface 2 manual",
    )
    kb.verify(candidate["profile_id"], operator="reviewer", evidence_note="Compared device label and official manual")
    engine = HardwareIntelligenceEngine(kb)
    result = engine.identify(DeviceObservation("usb", {"vid": "0x1234", "pid": "0x5678"}))
    assert result["identification_status"] == "identified"
    assert result["manufacturer"] == "Example"
    assert result["model"] == "Interface 2"


def test_unknown_profile_cannot_be_operator_verified_without_identity():
    kb = HardwareKnowledgeBase()
    profile = identify_device(DeviceObservation("serial", {"port": "COM9"}))
    kb.upsert(profile)
    with pytest.raises(ValueError, match="unknown profiles cannot be verified"):
        kb.verify(profile.profile_id, operator="tester", evidence_note="looks familiar")


def test_protocol_catalog_is_transport_neutral_and_declares_active_io():
    assert {"usb", "ble-gatt", "modbus", "opcua", "scpi", "artnet", "sacn", "midi"} <= set(PROTOCOLS)
    assert PROTOCOLS["modbus"].active_io is True
    assert PROTOCOLS["ble-gatt"].active_io is True


def test_adapter_registry_validates_and_isolates_failures():
    class Adapter:
        name = "fixture"
        def discover(self):
            return [{"device": "mock"}]
    registry = AdapterRegistry()
    registry.register(Adapter())
    assert registry.discover() == [{"adapter": "fixture", "device": "mock"}]
    with pytest.raises(ValueError):
        registry.register(Adapter())


def test_vendor_research_plan_does_not_claim_sources_were_found():
    plan = build_vendor_research_plan({"identifiers": {"vid": "1234", "pid": "5678"}})
    assert plan["status"] == "research_required"
    assert plan["credentials_required"] is False
    assert "not evidence" in plan["note"]


def test_driver_proposal_is_never_production_enabled():
    proposal = create_driver_proposal({"profile_id": "abc"}, "serial", ["identify", "read"])
    assert proposal["production_enabled"] is False
    assert proposal["approval_required"] is True
    assert proposal["status"] == "proposed_not_executable"
    assert proposal["validation"]["sandbox"] == "not_run"


def test_write_capable_driver_proposal_is_flagged():
    proposal = create_driver_proposal({"profile_id": "abc"}, "modbus", ["read", "write"])
    assert "interlocks" in proposal["safety_classification"]
    with pytest.raises(ValueError):
        create_driver_proposal({}, "modbus", ["arbitrary-command"])


def test_pci_vendor_device_identity_requires_verified_catalog_match():
    known=[{"identifiers":{"vendor_id":"0x8086","device_id":"0x1234"},
            "manufacturer":"Example","model":"PCI Accelerator","category":"semiconductor",
            "identification_status":"verified"}]
    observation=DeviceObservation("pcie",{"vendor_id":"0x8086","device_id":"0x1234"})
    profile=identify_device(observation,known)
    assert profile.identification_status=="identified"
    assert profile.model=="PCI Accelerator"
