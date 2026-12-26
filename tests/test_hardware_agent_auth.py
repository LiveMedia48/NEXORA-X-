import json
import pytest
from nexora.hardware.intelligence.agent_auth import get_agent_config,sign_agent_request,verify_agent_signature


def test_agent_config_requires_long_secret_and_valid_workspace(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_AGENT_KEYS",json.dumps({
        "client-1":{"secret":"x"*40,"workspace_id":"workspace_a"},
        "weak":{"secret":"short","workspace_id":"default"}}))
    assert get_agent_config("client-1")["workspace_id"]=="workspace_a"
    assert get_agent_config("weak") is None
    assert get_agent_config("missing") is None


def test_agent_hmac_signature_binds_timestamp_nonce_and_exact_body():
    secret="s"*40
    body=b'{"host_id":"host-a","inventory":[],"telemetry":[]}'
    signature=sign_agent_request(secret,"1798243200","nonce_1234567890123456",body)
    assert verify_agent_signature(secret,"1798243200","nonce_1234567890123456",body,signature)
    assert not verify_agent_signature(secret,"1798243201","nonce_1234567890123456",body,signature)
    assert not verify_agent_signature(secret,"1798243200","nonce_1234567890123456",body+b" ",signature)
    assert not verify_agent_signature(secret,"1798243200","short",body,signature)
