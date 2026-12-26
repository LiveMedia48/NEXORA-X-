import pytest
from nexora.hardware.intelligence.adaptive_ui import build_adaptive_dashboard,validate_component_layout
from nexora.hardware.intelligence.models import DeviceProfile
from nexora.hardware.intelligence.persistence import AdaptiveUIStore,PersistentHardwareKnowledgeBase
from nexora.storage.tenancy import set_current_workspace,reset_current_workspace

def profile(**changes):
    data=dict(profile_id="device-1",manufacturer=None,brand=None,model=None,category="unknown",
      hardware_revision=None,firmware_version=None,identifiers={"vid":"0xffff","pid":"0xeeee"},
      protocols=["usb"],capabilities={},evidence=[],confidence=.2,identification_status="unknown")
    data.update(changes);return DeviceProfile(**data)

def test_unknown_device_never_gets_guessed_metrics_or_controls():
    d=build_adaptive_dashboard(profile().to_dict(),role="admin")
    kinds={x["type"] for x in d["components"]}
    assert "unknown_discovery" in kinds
    assert not any(x["type"] in {"telemetry_metric","operation"} for x in d["components"])
    assert d["fixed_device_template"] is False

def test_capabilities_generate_widgets_and_role_gated_controls():
    p=profile(identification_status="identified",capabilities={
      "telemetry":[{"id":"engine_temperature","label":"Engine temperature","readable":True,"unit":"°C"}],
      "operations":[{"id":"engine_start","kind":"operation","available":True,"authorized":True,"safety_classification":"safety-critical"}]})
    d=build_adaptive_dashboard(p.to_dict(),role="viewer")
    metric=next(x for x in d["components"] if x["type"]=="telemetry_metric")
    operation=next(x for x in d["components"] if x["type"]=="operation")
    assert metric["latest_value"] is None and metric["unit"]=="°C"
    assert operation["enabled"] is False and operation["approval_required"] is True

def test_operator_operation_is_still_not_executable_from_dashboard():
    p=profile(capabilities={"operations":[{"id":"set_output","kind":"operation","available":True,"authorized":True,"required_role":"operator"}]})
    d=build_adaptive_dashboard(p.to_dict(),role="operator")
    op=next(x for x in d["components"] if x["type"]=="operation")
    assert op["enabled"] is True and op["execution_endpoint"] is None and op["approval_required"]

def test_intent_filters_by_capability_without_hiding_identity():
    p=profile(capabilities={"telemetry":[{"id":"temperature","label":"Temperature","readable":True},{"id":"fuel","label":"Fuel","readable":True}]})
    d=build_adaptive_dashboard(p.to_dict(),intent="temperature")
    ids={x["id"] for x in d["components"]}
    assert "device:identity" in ids and "telemetry:temperature" in ids and "telemetry:fuel" not in ids

def test_layout_rejects_unavailable_components():
    d=build_adaptive_dashboard(profile().to_dict())
    assert validate_component_layout(["device:identity"],d)==["device:identity"]
    try: validate_component_layout(["not-real"],d)
    except ValueError: pass
    else: raise AssertionError("unknown widget accepted")

def test_persistent_profiles_and_layouts_are_tenant_and_user_scoped(tmp_path):
    db=str(tmp_path/"nexora.db");kb=PersistentHardwareKnowledgeBase(db);layouts=AdaptiveUIStore(db)
    token=set_current_workspace("workspace_a")
    try:
        kb.upsert(profile());layouts.save_layout("user-a","device-1",["device:identity"])
        assert kb.get("device-1") is not None
        assert layouts.get_layout("user-a","device-1")==["device:identity"]
        assert layouts.get_layout("user-b","device-1") is None
    finally: reset_current_workspace(token)
    token=set_current_workspace("workspace_b")
    try:
        assert kb.get("device-1") is None
        assert layouts.get_layout("user-a","device-1") is None
    finally: reset_current_workspace(token)


def test_layout_validation_rejects_non_string_and_blank_component_ids():
    dashboard=build_adaptive_dashboard(profile().to_dict())
    for invalid in (["device:identity", {}], [" "], ["x" * 129]):
        with pytest.raises(ValueError):
            validate_component_layout(invalid,dashboard)
    store=AdaptiveUIStore(":memory:")
    with pytest.raises(ValueError):
        store.save_layout("user-a","device-1",["device:identity",{}])


def test_admin_identity_verification_preserves_original_evidence_provenance(tmp_path):
    db=str(tmp_path/"verification.db")
    kb=PersistentHardwareKnowledgeBase(db)
    token=set_current_workspace("workspace_verify")
    try:
        original={"source":"usb_descriptor","field":"product_id","value":"0x1234",
                  "confidence":0.7,"verified":False}
        kb.upsert(profile(manufacturer="Example",model="Device",
                          identification_status="identified",evidence=[original]))
        verified=kb.verify("device-1",operator="admin-1",
                           evidence_note="Compared product label with manufacturer datasheet")
        assert verified["identification_status"]=="verified"
        assert verified["evidence"][0]["source"]=="usb_descriptor"
        assert verified["evidence"][0]["verified"] is False
        attestation=verified["evidence"][-1]
        assert attestation["source"]=="administrator_attestation"
        assert attestation["verified"] is True
        assert attestation["operator"]=="admin-1"
        assert verified["verification"][-1]["evidence_note"].startswith("Compared product")
    finally:
        reset_current_workspace(token)


def test_non_finite_confidence_is_rendered_as_zero():
    p=profile(confidence=float("nan"))
    dashboard=build_adaptive_dashboard(p.to_dict())
    identity=next(x for x in dashboard["components"] if x["type"]=="device_identity")
    assert identity["confidence"]==0.0


def test_live_telemetry_values_are_injected_only_from_authenticated_store():
    p=profile(identification_status="identified",capabilities={"telemetry":[
        {"id":"engine_temperature","label":"Engine temperature","readable":True,"unit":"°C"}]})
    waiting=build_adaptive_dashboard(p.to_dict())
    from datetime import datetime,timezone
    live=build_adaptive_dashboard(p.to_dict(),telemetry_values={"engine_temperature":87.5},
                                  telemetry_observed_at=datetime.now(timezone.utc).isoformat())
    assert next(x for x in waiting["components"] if x["type"]=="telemetry_metric")["latest_value"] is None
    metric=next(x for x in live["components"] if x["type"]=="telemetry_metric")
    assert metric["latest_value"]==87.5 and metric["state"]=="live"


def test_remote_agent_store_is_workspace_scoped_and_replay_protected(tmp_path):
    from nexora.hardware.intelligence.persistence import HardwareAgentStore
    from nexora.storage.tenancy import set_current_workspace,reset_current_workspace
    store=HardwareAgentStore(str(tmp_path/"agents.db"))
    token=set_current_workspace("workspace_agent_a")
    try:
        result=store.ingest("agent-1","host-1","nonce_1234567890123456",
            [{"type":"usb","vendor_id":"0x1234"}],
            [{"profile_id":"device-1","timestamp":"2026-12-26T00:00:00+00:00","metrics":{"temperature":42.5}}],
            timestamp_epoch=1798243200)
        assert result["accepted"] is True
        assert store.latest_telemetry("device-1")[0]["metrics"]["temperature"]==42.5
        assert store.list_hosts()[0]["host_id"]=="host-1"
        with pytest.raises(ValueError,match="replayed"):
            store.ingest("agent-1","host-1","nonce_1234567890123456",[],[],timestamp_epoch=1798243200)
    finally:
        reset_current_workspace(token)
    token=set_current_workspace("workspace_agent_b")
    try:
        assert store.latest_telemetry("device-1")==[]
        assert store.list_hosts()==[]
    finally:
        reset_current_workspace(token)


def test_telemetry_values_are_marked_stale_after_freshness_window():
    from datetime import datetime,timezone,timedelta
    p=profile(identification_status="identified",capabilities={"telemetry":[
        {"id":"engine_temperature","label":"Engine temperature","readable":True}]})
    old=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
    d=build_adaptive_dashboard(p.to_dict(),telemetry_values={"engine_temperature":90},
                               telemetry_observed_at=old)
    metric=next(x for x in d["components"] if x["type"]=="telemetry_metric")
    assert metric["latest_value"]==90 and metric["state"]=="stale"


def test_capability_descriptors_are_persisted_with_unverified_provenance(tmp_path):
    db=str(tmp_path/"capabilities.db")
    kb=PersistentHardwareKnowledgeBase(db)
    token=set_current_workspace("workspace_caps")
    try:
        kb.upsert(profile())
        updated=kb.update_capabilities("device-1",{
            "telemetry":[{"id":"engine_temperature","readable":True,"status":"partial"}],
            "operations":[],"protocols":["J1939"]},
            operator="admin-1",evidence_note="Compared with vendor service manual",
            source_url="https://vendor.example/manual")
        assert updated["capabilities"]["protocols"]==["J1939"]
        assert updated["evidence"][-1]["source"]=="administrator_capability_registration"
        assert updated["evidence"][-1]["verified"] is False
        assert kb.get("device-1")["capabilities"]["telemetry"][0]["id"]=="engine_temperature"
    finally:
        reset_current_workspace(token)


def test_registered_protocols_appear_when_top_level_protocols_are_missing():
    d=build_adaptive_dashboard(profile(protocols=[],capabilities={"protocols":["SAE J1939","CAN"]}).to_dict())
    protocols=next(x for x in d["components"] if x["type"]=="protocol_inventory")
    assert protocols["items"]==["SAE J1939","CAN"]


def test_remote_telemetry_merges_latest_value_per_metric(tmp_path):
    from datetime import datetime,timezone,timedelta
    from nexora.hardware.intelligence.persistence import HardwareAgentStore
    store=HardwareAgentStore(str(tmp_path/"metric-history.db"))
    token=set_current_workspace("workspace_metric_merge")
    try:
        now=datetime.now(timezone.utc)
        store.ingest("agent-1","host-1","nonce_metric_000000001",[],[
            {"profile_id":"device-1","timestamp":(now-timedelta(seconds=10)).isoformat(),
             "metrics":{"engine_temperature":82.0}}],timestamp_epoch=int(now.timestamp()))
        store.ingest("agent-1","host-1","nonce_metric_000000002",[],[
            {"profile_id":"device-1","timestamp":now.isoformat(),
             "metrics":{"engine_rpm":1800.0}}],timestamp_epoch=int(now.timestamp()))
        latest=store.latest_metric_values("device-1")
        assert latest["values"]=={"engine_rpm":1800.0,"engine_temperature":82.0}
        assert set(latest["observed_at"])=={"engine_rpm","engine_temperature"}
    finally:
        reset_current_workspace(token)


def test_per_metric_freshness_is_calculated_independently():
    from datetime import datetime,timezone,timedelta
    p=profile(identification_status="identified",capabilities={"telemetry":[
        {"id":"engine_temperature","readable":True},{"id":"engine_rpm","readable":True}]})
    now=datetime.now(timezone.utc)
    d=build_adaptive_dashboard(p.to_dict(),
        telemetry_values={"engine_temperature":85,"engine_rpm":1800},
        telemetry_observed_at={"engine_temperature":(now-timedelta(minutes=8)).isoformat(),
                               "engine_rpm":now.isoformat()})
    metrics={x["capability_id"]:x for x in d["components"] if x["type"]=="telemetry_metric"}
    assert metrics["engine_temperature"]["state"]=="stale"
    assert metrics["engine_rpm"]["state"]=="live"
