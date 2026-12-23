from fastapi.testclient import TestClient

from nexora.main import app
from nexora.cybersecurity.code_audit import audit_source

client = TestClient(app)


def test_static_audit_detects_unsafe_primitives_and_redacts_secrets():
    source = '''
import os
import hashlib
api_key = "sk-example-very-long-secret-value"
value = eval("2 + 2")
os.system("echo test")
digest = hashlib.md5(b"data")
'''
    result = audit_source(source)
    rules = {finding["rule"] for finding in result["findings"]}
    assert {"DYN001", "CMD001", "CRY001", "SEC001"} <= rules
    assert "sk-example-very-long-secret-value" not in str(result)
    assert result["summary"]["high"] >= 2


def test_static_audit_detects_shell_and_disabled_tls():
    source = '''
import subprocess
import requests
subprocess.run(["echo", "x"], shell=True)
requests.get("https://example.invalid", verify=False)
'''
    rules = {item["rule"] for item in audit_source(source)["findings"]}
    assert "CMD002" in rules
    assert "TLS001" in rules


def test_static_audit_does_not_flag_safe_loader():
    result = audit_source("""import yaml
yaml.load(data, Loader=yaml.SafeLoader)""")
    assert not any(item["rule"] == "SER002" for item in result["findings"])


def test_static_audit_reports_parse_errors_without_execution():
    result = audit_source("if :")
    assert result["parse_ok"] is False
    assert result["findings"][0]["rule"] == "PARSE001"


def test_static_code_audit_api():
    response = client.post("/api/v1/security/code-audit", json={
        "source": "value = eval('1 + 1')"
    })
    assert response.status_code == 200
    assert response.json()["summary"]["total"] == 1
