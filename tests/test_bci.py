import math

from fastapi.testclient import TestClient

from nexora.main import app
from nexora.bci.signal import estimate_eeg_bandpower

client = TestClient(app)


def test_eeg_bandpower_identifies_alpha_sine():
    rate = 128
    samples = [math.sin(2 * math.pi * 10 * i / rate) for i in range(128)]
    result = estimate_eeg_bandpower(samples, rate)
    assert result["dominant_band"] == "alpha"
    assert result["band_power"]["alpha"] > result["band_power"]["delta"]


def test_eeg_bandpower_rejects_too_short_signal():
    import pytest
    with pytest.raises(ValueError):
        estimate_eeg_bandpower([0.0] * 10, 128)


def test_bci_api_endpoint():
    samples = [math.sin(2 * math.pi * 10 * i / 128) for i in range(128)]
    response = client.post("/api/v1/bci/eeg/bandpower", json={
        "samples": samples, "sampling_rate_hz": 128
    })
    assert response.status_code == 200
    assert response.json()["dominant_band"] == "alpha"
