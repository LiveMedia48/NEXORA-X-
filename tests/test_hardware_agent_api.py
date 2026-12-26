import asyncio
import json
import secrets
import time
from datetime import datetime,timezone
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

from nexora.hardware.intelligence import api
from nexora.hardware.intelligence.agent_auth import sign_agent_request
from nexora.hardware.intelligence.persistence import HardwareAgentStore,PersistentHardwareKnowledgeBase
from nexora.hardware.intelligence.models import DeviceProfile
from nexora.storage.tenancy import set_current_workspace,reset_current_workspace


class SignedRequest:
    def __init__(self,headers,body):
        self.headers=headers
        self._body=body
    async def body(self):
        return self._body


def _profile():
    return DeviceProfile(profile_id="machine-1",manufacturer="Example",brand="Example",
        model="Machine ECU",category="industrial-controller",hardware_revision=None,
        firmware_version=None,identifiers={},protocols=["J1939"],
        capabilities={"telemetry":[{"id":"engine_rpm","readable":True,"unit":"rpm"}]},
        evidence=[],confidence=.8,identification_status="identified")


def test_signed_agent_ingestion_persists_only_declared_metrics(tmp_path,monkeypatch):
    workspace=set_current_workspace("agent_api_workspace")
    try:
        kb=PersistentHardwareKnowledgeBase(str(tmp_path/"agent-api.db"))
        store=HardwareAgentStore(str(tmp_path/"agent-api.db"))
        kb.upsert(_profile())
        monkeypatch.setattr(api,"knowledge",kb)
        monkeypatch.setattr(api,"agent_store",store)
        secret="A"*48
        monkeypatch.setenv("NEXORA_HARDWARE_AGENT_KEYS",json.dumps({
            "client-1":{"secret":secret,"workspace_id":"agent_api_workspace"}}))
        timestamp=str(int(time.time()))
        nonce=secrets.token_urlsafe(24)
        body=json.dumps({"host_id":"host-1","inventory":[{"category":"pci","observation":{"vendor_id":"0x1234"}}],
            "telemetry":[{"profile_id":"machine-1","timestamp":datetime.now(timezone.utc).isoformat(),
                          "metrics":{"engine_rpm":1850}}]},separators=(",",":")).encode()
        signature=sign_agent_request(secret,timestamp,nonce,body)
        request=SignedRequest({"x-nexora-agent":"client-1","x-nexora-timestamp":timestamp,
            "x-nexora-nonce":nonce,"x-nexora-signature":signature},body)
        result=asyncio.run(api.ingest_remote_agent_report(request))
        assert result["accepted"] is True
        assert store.latest_telemetry("machine-1")[0]["metrics"]=={"engine_rpm":1850.0}
        with pytest.raises(HTTPException) as replay:
            asyncio.run(api.ingest_remote_agent_report(request))
        assert replay.value.status_code==422
    finally:
        reset_current_workspace(workspace)


def test_signed_agent_rejects_undeclared_telemetry_metric(tmp_path,monkeypatch):
    workspace=set_current_workspace("agent_api_workspace_2")
    try:
        kb=PersistentHardwareKnowledgeBase(str(tmp_path/"agent-api-2.db"))
        kb.upsert(_profile())
        monkeypatch.setattr(api,"knowledge",kb)
        monkeypatch.setattr(api,"agent_store",HardwareAgentStore(str(tmp_path/"agent-api-2.db")))
        secret="B"*48
        monkeypatch.setenv("NEXORA_HARDWARE_AGENT_KEYS",json.dumps({
            "client-2":{"secret":secret,"workspace_id":"agent_api_workspace_2"}}))
        timestamp=str(int(time.time()));nonce=secrets.token_urlsafe(24)
        body=json.dumps({"host_id":"host-2","inventory":[],"telemetry":[
            {"profile_id":"machine-1","timestamp":datetime.now(timezone.utc).isoformat(),
             "metrics":{"private_unregistered_metric":12}}]},separators=(",",":")).encode()
        request=SignedRequest({"x-nexora-agent":"client-2","x-nexora-timestamp":timestamp,
            "x-nexora-nonce":nonce,"x-nexora-signature":sign_agent_request(secret,timestamp,nonce,body)},body)
        with pytest.raises(HTTPException) as error:
            asyncio.run(api.ingest_remote_agent_report(request))
        assert error.value.status_code==422
    finally:
        reset_current_workspace(workspace)
