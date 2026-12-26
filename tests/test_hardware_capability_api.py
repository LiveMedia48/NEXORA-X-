from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from nexora.hardware.intelligence import api
from nexora.hardware.intelligence.models import DeviceProfile
from nexora.hardware.intelligence.persistence import PersistentHardwareKnowledgeBase
from nexora.storage.tenancy import set_current_workspace,reset_current_workspace


def _profile():
    return DeviceProfile(profile_id="machine-cap-1",manufacturer="Example",brand="Example",
        model="ECU",category="industrial-controller",hardware_revision=None,firmware_version=None,
        identifiers={},protocols=["CAN"],capabilities={},evidence=[],confidence=.8,
        identification_status="identified")


def _request(role):
    return SimpleNamespace(state=SimpleNamespace(principal={"role":role,"user_id":role+"-1"}))


def test_admin_capability_registration_creates_partial_descriptors_only(tmp_path,monkeypatch):
    token=set_current_workspace("capability_api_workspace")
    try:
        kb=PersistentHardwareKnowledgeBase(str(tmp_path/"capability-api.db"))
        kb.upsert(_profile())
        monkeypatch.setattr(api,"knowledge",kb)
        payload=api.CapabilityRegistrationRequest(
            telemetry=[{"id":"engine_rpm","label":"Engine RPM","readable":True,"unit":"rpm"}],
            operations=[{"id":"engine_start","label":"Start engine"}],
            protocols=["SAE J1939"],source_url="https://vendor.example/manual",
            evidence_note="Descriptor names checked against vendor manual.")
        result=api.register_device_capability_descriptors("machine-cap-1",payload,_request("admin"))
        assert result["capabilities"]["telemetry"][0]["id"]=="engine_rpm"
        operation=result["capabilities"]["operations"][0]
        assert operation["available"] is False and operation["authorized"] is False
        assert operation["requires_approval"] is True
        saved=kb.get("machine-cap-1")
        assert saved["evidence"][-1]["verified"] is False
    finally:
        reset_current_workspace(token)


def test_non_admin_cannot_register_capabilities(tmp_path,monkeypatch):
    token=set_current_workspace("capability_api_workspace_2")
    try:
        kb=PersistentHardwareKnowledgeBase(str(tmp_path/"capability-api-2.db"))
        kb.upsert(_profile())
        monkeypatch.setattr(api,"knowledge",kb)
        payload=api.CapabilityRegistrationRequest(source_url="https://vendor.example/manual",
            evidence_note="Valid evidence note for this test.")
        with pytest.raises(HTTPException) as error:
            api.register_device_capability_descriptors("machine-cap-1",payload,_request("operator"))
        assert error.value.status_code==403
    finally:
        reset_current_workspace(token)
