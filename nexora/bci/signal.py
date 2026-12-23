"""Offline EEG band-power estimator using a Hann-windowed direct DFT."""
from __future__ import annotations
import math


BANDS = {
    "delta": (0.5, 4.0),
    "theta": (4.0, 8.0),
    "alpha": (8.0, 13.0),
    "beta": (13.0, 30.0),
    "gamma": (30.0, 45.0),
}


def estimate_eeg_bandpower(samples: list[float], sampling_rate_hz: float) -> dict[str, object]:
    count = len(samples)
    rate = float(sampling_rate_hz)
    if not 32 <= count <= 1024:
        raise ValueError("samples must contain 32 to 1024 points")
    if not math.isfinite(rate) or not 90 <= rate <= 1000:
        raise ValueError("sampling_rate_hz must be between 90 and 1000")
    values = [float(x) for x in samples]
    if any(not math.isfinite(x) for x in values):
        raise ValueError("EEG samples must be finite")
    mean = sum(values) / count
    centered = [x - mean for x in values]
    windowed = [
        centered[i] * (0.5 - 0.5 * math.cos(2 * math.pi * i / (count - 1)))
        for i in range(count)
    ]
    powers: list[tuple[float, float]] = []
    for k in range(count // 2 + 1):
        real = 0.0
        imag = 0.0
        for i, sample in enumerate(windowed):
            angle = 2 * math.pi * k * i / count
            real += sample * math.cos(angle)
            imag -= sample * math.sin(angle)
        frequency = k * rate / count
        power = (real * real + imag * imag) / (count * count)
        powers.append((frequency, power))
    band_power = {
        name: round(sum(power for frequency, power in powers if low <= frequency < high), 10)
        for name, (low, high) in BANDS.items()
    }
    return {
        "sample_count": count,
        "sampling_rate_hz": rate,
        "duration_seconds": count / rate,
        "band_power": band_power,
        "dominant_band": max(band_power, key=band_power.get),
        "method": "mean removal + Hann window + direct DFT",
        "scope": "Offline signal research only; not a medical diagnosis or live BCI connection.",
    }
