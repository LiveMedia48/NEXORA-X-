from fastapi.testclient import TestClient
from nexora.main import app
from nexora.cybersecurity.baseline import assess_baseline
from nexora.hardware.simulators import simulate_quantum_circuit, simulate_robot_command
from nexora.storage.sqlite import SQLiteStore

client = TestClient(app)

def test_sqlite_notes_survive_store_recreation(tmp_path):
    path = str(tmp_path / "nexora.db")
    first = SQLiteStore(path)
    first.create_note("persist", "saved", ["test"], "2026-01-01T00:00:00Z")
    second = SQLiteStore(path)
    assert second.list_notes()[0]["title"] == "persist"

def test_security_baseline_score():
    result = assess_baseline({"debug": False, "https": True,
        "secret_is_default": False, "least_privilege": True, "backups": True})
    assert result["score"] == 100

def test_robot_simulator_never_claims_hardware_execution():
    result = simulate_robot_command("move_demo", {"distance_m": 1})
    assert result["hardware_connected"] is False
    assert result["executed_on_physical_device"] is False

def test_quantum_gate_validation():
    assert simulate_quantum_circuit(2, ["H", "CNOT"])["gate_count"] == 2

def test_ai_local_provider():
    from nexora.ai.providers import get_provider
    assert get_provider("local").generate("hello").provider == "local-echo"

def test_new_api_routes():
    response = client.get("/api/v1/system/diagnostics")
    assert response.status_code == 200


def test_persistent_research_note_api():
    response = client.post("/api/v1/storage/research-notes",
        json={"title": "API persisted", "body": "stored in SQLite", "tags": ["api"]})
    assert response.status_code == 201
    assert response.json()["title"] == "API persisted"
    listed = client.get("/api/v1/storage/research-notes")
    assert any(item["title"] == "API persisted" for item in listed.json()["items"])


def test_ollama_provider_rejects_non_loopback_urls():
    import pytest
    from nexora.ai.providers import OllamaProvider
    with pytest.raises(ValueError):
        OllamaProvider(base_url="https://example.com")


def test_ollama_provider_accepts_localhost_configuration():
    from nexora.ai.providers import OllamaProvider
    provider = OllamaProvider(base_url="http://127.0.0.1:11434", model="test-model")
    assert provider.model == "test-model"
