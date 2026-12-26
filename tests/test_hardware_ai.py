import json
from types import SimpleNamespace

from nexora.hardware.intelligence.ai import AIHardwareAssistant


class FakeProvider:
    def __init__(self, text):
        self.text = text
        self.prompt = None
    def generate(self, prompt):
        self.prompt = prompt
        return SimpleNamespace(provider="fake", model="fixture", text=self.text)


def test_ai_hypothesis_never_mutates_profile_and_redacts_unique_identifiers():
    provider = FakeProvider(json.dumps({
        "manufacturer": None, "brand": None, "model": None,
        "category": "unknown", "protocol_hypotheses": ["usb"],
        "evidence_needed": ["official model label"],
        "rationale": "VID/PID alone is insufficient.", "confidence": 0.2,
    }))
    assistant = AIHardwareAssistant(lambda name: provider)
    result = assistant.analyze({
        "transport": "usb",
        "identifiers": {"vid": "0x1234", "pid": "0x5678",
                        "serial_number": "PRIVATE-SERIAL", "mac_address": "AA:BB"},
        "metadata": {"manufacturer": "Example", "serial_number": "PRIVATE-SERIAL"},
        "protocols": ["usb"], "capabilities": {},
    }, "ollama")
    assert result["status"] == "unverified_ai_hypothesis"
    assert result["profile_updated"] is False
    assert "PRIVATE-SERIAL" not in provider.prompt
    assert "AA:BB" not in provider.prompt


def test_ai_invalid_output_is_rejected_without_profile_change():
    provider = FakeProvider("not-json")
    result = AIHardwareAssistant(lambda name: provider).analyze(
        {"transport": "usb", "identifiers": {}, "metadata": {}, "protocols": []},
        "ollama",
    )
    assert result["status"] == "invalid_ai_output"
    assert result["hypothesis"] is None
    assert "profile_updated" not in result


def test_ai_assistant_rejects_unconfigured_provider_names():
    import pytest
    with pytest.raises(ValueError):
        AIHardwareAssistant().analyze({}, "local")
