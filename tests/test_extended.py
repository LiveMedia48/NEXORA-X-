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


def test_quantum_hadamard_statevector_probabilities():
    result = simulate_quantum_circuit(1, ["H"])
    assert result["normalization"] == 1.0
    assert result["probabilities"] == {"0": 0.5, "1": 0.5}
    assert result["mode"] == "statevector-simulation"


def test_quantum_bell_state_entanglement():
    result = simulate_quantum_circuit(2, ["H", "CNOT"])
    assert result["probabilities"] == {"00": 0.5, "11": 0.5}


def test_quantum_parameterized_gate_targets():
    result = simulate_quantum_circuit(2, [{"name": "X", "target": 1}])
    assert result["probabilities"] == {"10": 1.0}


def test_quantum_rejects_invalid_control_target():
    import pytest
    with pytest.raises(ValueError):
        simulate_quantum_circuit(2, [{"name": "CNOT", "control": 1, "target": 1}])


def test_robot_simulator_enforces_motion_limits():
    import pytest
    with pytest.raises(ValueError):
        simulate_robot_command("move_demo", {"distance_m": 100})
    demo = simulate_robot_command("move_demo", {"distance_m": 1, "heading_deg": 90})
    assert demo["simulated_pose"]["x_m"] == 0
    assert demo["simulated_pose"]["y_m"] == 1


def test_digital_twin_history_keeps_prior_states(tmp_path):
    path = str(tmp_path / "twins.db")
    twin_store = SQLiteStore(path)
    twin_store.save_twin("motor-1", {"rpm": 100}, "2026-12-23T10:00:00Z")
    twin_store.save_twin("motor-1", {"rpm": 200}, "2026-12-23T10:01:00Z")
    history = twin_store.list_twin_history("motor-1")
    assert len(history) == 2
    assert history[0]["state"]["rpm"] == 200
    assert history[1]["state"]["rpm"] == 100


def test_response_has_browser_security_headers():
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_api_rate_limit_returns_429(monkeypatch):
    from nexora import main
    from nexora.config import settings
    main._REQUEST_BUCKETS.clear()
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    first = client.get("/api/v1/capabilities")
    second = client.get("/api/v1/capabilities")
    third = client.get("/api/v1/capabilities")
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.headers["retry-after"] == "60"
    assert third.headers["x-frame-options"] == "DENY"
    main._REQUEST_BUCKETS.clear()


def test_digital_twin_rejects_non_finite_and_oversized_state():
    import pytest
    from nexora.digital_twin.engine import digital_twin
    with pytest.raises(ValueError):
        digital_twin.create_or_update("invalid", {"value": float("nan")})
    with pytest.raises(ValueError):
        digital_twin.create_or_update("oversized", {"payload": "x" * 70000})


def test_digital_twin_api_rejects_oversized_state():
    response = client.post("/api/v1/digital-twins/state", json={
        "twin_id": "too-large", "state": {"payload": "x" * 70000}
    })
    assert response.status_code == 422
