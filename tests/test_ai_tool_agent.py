import json
from types import SimpleNamespace

import pytest

from nexora.ai import tool_agent


def _provider(name):
    return SimpleNamespace(model="test-model", api_key="test-key")


def test_openai_tool_call_executes_registered_safe_tool_then_returns_final(monkeypatch):
    monkeypatch.setattr(tool_agent, "get_provider", _provider)
    responses = iter([
        {"id": "response-1", "output": [{
            "type": "function_call", "name": "circular_orbit",
            "arguments": json.dumps({"altitude_km": 400}), "call_id": "call-1"
        }]},
        {"output": [{
            "type": "message",
            "content": [{"type": "output_text", "text": "Orbit calculated."}]
        }]},
    ])
    monkeypatch.setattr(tool_agent, "_post_json", lambda *args, **kwargs: next(responses))
    result = tool_agent.run_tool_agent("openai", "Calculate a 400 km orbit.")
    assert result["completed"] is True
    assert result["text"] == "Orbit calculated."
    assert result["tool_calls"][0]["name"] == "circular_orbit"
    assert result["tool_calls"][0]["result"]["orbital_period_minutes"] > 90


def test_anthropic_tool_call_round_trip(monkeypatch):
    monkeypatch.setattr(tool_agent, "get_provider", _provider)
    responses = iter([
        {"content": [{
            "type": "tool_use", "id": "tool-1", "name": "xrd_d_spacing",
            "input": {"wavelength_angstrom": 1.5406, "two_theta_deg": 60}
        }]},
        {"content": [{"type": "text", "text": "The d-spacing was calculated."}]},
    ])
    monkeypatch.setattr(tool_agent, "_post_json", lambda *args, **kwargs: next(responses))
    result = tool_agent.run_tool_agent("anthropic", "Calculate the XRD spacing.")
    assert result["completed"] is True
    assert result["text"] == "The d-spacing was calculated."
    assert result["tool_calls"][0]["result"]["d_spacing_angstrom"] > 0


def test_gemini_tool_call_round_trip(monkeypatch):
    monkeypatch.setattr(tool_agent, "get_provider", _provider)
    responses = iter([
        {"candidates": [{"content": {"role": "model", "parts": [{
            "functionCall": {"name": "photonic_mzi",
                             "args": {"phase_a_rad": 0, "phase_b_rad": 0}}
        }]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [
            {"text": "Interferometer simulation complete."}
        ]}}]},
    ])
    monkeypatch.setattr(tool_agent, "_post_json", lambda *args, **kwargs: next(responses))
    result = tool_agent.run_tool_agent("gemini", "Run an interferometer simulation.")
    assert result["completed"] is True
    assert result["text"] == "Interferometer simulation complete."
    assert result["tool_calls"][0]["result"]["total_output_power_mw"] == 1


def test_tool_agent_never_exposes_sensitive_approval_tools():
    names = {item["name"] for item in tool_agent.list_safe_tools()}
    assert "energy_balance" not in names
    assert "robot_simulation" not in names
    with pytest.raises(ValueError, match="do not require operator approval"):
        tool_agent.run_tool_agent("openai", "Run a tool.", allowed_tools=["energy_balance"])


def test_tool_agent_enforces_call_limit(monkeypatch):
    monkeypatch.setattr(tool_agent, "get_provider", _provider)
    monkeypatch.setattr(tool_agent, "_post_json", lambda *args, **kwargs: {
        "id": "response-limit", "output": [{
            "type": "function_call", "name": "circular_orbit",
            "arguments": json.dumps({"altitude_km": 400}), "call_id": "call-limit"
        }]
    })
    result = tool_agent.run_tool_agent("openai", "Calculate repeatedly.", max_tool_calls=1)
    assert result["completed"] is False
    assert len(result["tool_calls"]) == 1
    assert "limit reached" in result["text"].lower()


def test_ai_tool_agent_api(monkeypatch):
    from fastapi.testclient import TestClient
    from nexora.main import app

    client = TestClient(app)
    monkeypatch.setattr(tool_agent, "run_tool_agent", lambda *args, **kwargs: {
        "provider": "openai", "model": "test-model", "text": "done",
        "tool_calls": [], "completed": True,
    })
    response = client.post("/api/v1/ai/agent-run", json={
        "provider": "openai", "prompt": "Do a bounded calculation."
    })
    assert response.status_code == 200
    assert response.json()["completed"] is True
    catalog = client.get("/api/v1/ai/tools")
    assert catalog.status_code == 200
    assert "energy_balance" not in {item["name"] for item in catalog.json()["items"]}


def test_research_publication_search_is_exposed_as_bounded_read_only_tool(monkeypatch):
    from nexora.research import connectors
    monkeypatch.setattr(connectors, "search_publications", lambda provider, query, limit: {
        "provider": provider, "query": query, "count": 1, "items": [
            {"external_id": "2401.12345", "title": "Test paper",
             "evidence_text": "Untrusted abstract text."}
        ],
    })
    names = {item["name"] for item in tool_agent.list_safe_tools()}
    assert "research_publication_search" in names
    result = tool_agent.tool_registry.execute("research_publication_search", {
        "provider": "arxiv", "query": "multimodal robotics", "limit": 5
    })
    assert result["items"][0]["external_id"] == "2401.12345"
    with pytest.raises(ValueError):
        tool_agent.tool_registry.execute("research_publication_search", {
            "provider": "unknown", "query": "multimodal robotics", "limit": 5
        })
    with pytest.raises(ValueError):
        tool_agent.tool_registry.execute("research_publication_search", {
            "provider": "arxiv", "query": "ab", "limit": 5
        })
    with pytest.raises(ValueError):
        tool_agent.tool_registry.execute("research_publication_search", {
            "provider": "arxiv", "query": "multimodal robotics", "limit": 100
        })
