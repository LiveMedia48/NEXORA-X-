"""Capability roadmap. 'planned' means not yet implemented or integrated."""

from typing import TypedDict


class Capability(TypedDict):
    id: str
    name: str
    status: str
    requirement: str
    description: str


CAPABILITIES: list[Capability] = [
    {"id": "ai", "name": "Artificial Intelligence", "status": "implemented-foundation", "requirement": "local-or-optional-provider", "description": "Local echo plus optional loopback-only Ollama, OpenAI Responses, Anthropic Messages and Google Gemini providers; credentials remain server-side."},
    {"id": "agents", "name": "Autonomous Agents", "status": "implemented-foundation", "requirement": "model-provider-and-permissions", "description": "Allow-listed tool execution, explicit approval gates, durable SQLite queue with leased workers and retries, dependency-aware workflow DAGs, schedules and persistent audit events."},
    {"id": "robotics", "name": "Robotics and Physical AI", "status": "simulator-plus-configurable-hardware-bridge", "requirement": "hardware-driver-for-physical-control", "description": "Bounded 2D motion simulation with distance, speed and heading limits; no physical device driver."},
    {"id": "quantum", "name": "Quantum Computing", "status": "simulator-plus-configurable-provider-bridge", "requirement": "optional-provider-account-for-hardware", "description": "Ideal noiseless statevector simulator for up to 12 qubits with H, X, Y, Z and CNOT gates."},
    {"id": "cybersecurity", "name": "Cybersecurity", "status": "baseline-static-audit-plus-configurable-siem-bridge", "requirement": "authorized-source-review-and-external-telemetry-for-advanced-scanning", "description": "Configuration baseline checks and AST-based source audit; no penetration testing or endpoint scanning."},
    {"id": "biotech", "name": "Biotechnology and Bio-AI", "status": "dna-sequence-analysis", "requirement": "validated-domain-datasets-for-advanced-workflows", "description": "Basic DNA alphabet, base counts, GC content and reverse-complement analysis; not clinical interpretation."},
    {"id": "spatial", "name": "Spatial Computing and XR", "status": "3d-transform-plus-configurable-xr-bridge", "requirement": "headset-and-vendor-sdk-for-live-xr", "description": "Right-handed 3D rigid transform composition; XR device runtime integration is separate."},
    {"id": "digital-twins", "name": "Digital Twins", "status": "state-snapshot-foundation", "requirement": "domain-models-and-optional-sensors", "description": "Persistent digital-twin state, timestamped snapshots and history; live sensor/device ingestion requires an external connector."},
    {"id": "bci", "name": "Brain-Computer Interfaces", "status": "offline-analysis-plus-configurable-device-bridge", "requirement": "compatible-device-and-sdk-for-live-streaming", "description": "Offline EEG band-power estimation using a windowed DFT; no live headset connection or medical interpretation."},
    {"id": "edge-iot", "name": "Edge AI and IoT", "status": "telemetry-validation-plus-configurable-device-bridge", "requirement": "edge-hardware-and-drivers-for-live-devices", "description": "Validated ISO-8601 telemetry payloads and finite numeric metric validation."},
    {"id": "nanotechnology", "name": "Nanotechnology and Advanced Materials", "status": "bragg-law-calculator", "requirement": "validated-material-datasets-and-specialist-simulation", "description": "Bragg-law XRD d-spacing calculator; not a material-property database."},
    {"id": "energy", "name": "Future Energy", "status": "basic-simulation", "requirement": "engineering-models-and-data", "description": "Energy system modelling and data adapters."},
    {"id": "space", "name": "Space Technology", "status": "orbit-calculator-plus-configurable-telemetry-bridge", "requirement": "mission-datasets-and-perturbation-models-for-advanced-analysis", "description": "Ideal two-body circular Earth orbit estimates."},
    {"id": "advanced-computing", "name": "Neuromorphic and Photonic Computing", "status": "lif-neuron-and-photonic-mzi-simulators", "requirement": "validated-specialist-models-and-hardware-for-advanced-analysis", "description": "Discrete-time leaky integrate-and-fire neuron and ideal lossless Mach-Zehnder interferometer simulations."},
]


def list_capabilities() -> list[Capability]:
    """Return independent copies of catalog entries."""
    return [item.copy() for item in CAPABILITIES]
