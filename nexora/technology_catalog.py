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
    {"id": "robotics", "name": "Robotics and Physical AI", "status": "simulator-plus-generic-hardware-transports-and-vendor-plugins", "requirement": "model-specific-driver-plugin-and-safety-commissioning", "description": "Bounded 2D motion simulation plus Modbus TCP, SCPI/TCP, MQTT, OPC UA, serial JSON, HTTPS and vendor-plugin transports; robot-specific kinematics, safety interlocks and commissioning remain model-specific."},
    {"id": "quantum", "name": "Quantum Computing", "status": "simulator-plus-provider-transport-plugin", "requirement": "quantum-provider-account-and-vendor-sdk", "description": "Ideal noiseless statevector simulator for up to 12 qubits plus configurable HTTPS/vendor-plugin transport for authorized quantum hardware providers."},
    {"id": "cybersecurity", "name": "Cybersecurity", "status": "baseline-static-audit-plus-configurable-siem-bridge", "requirement": "authorized-source-review-and-external-telemetry-for-advanced-scanning", "description": "Configuration baseline checks and AST-based source audit; no penetration testing or endpoint scanning."},
    {"id": "biotech", "name": "Biotechnology and Bio-AI", "status": "dna-analysis-plus-lab-instrument-transports", "requirement": "validated-domain-datasets-and-vendor-instrument-sdk", "description": "Basic DNA analysis plus generic SCPI/TCP, Modbus, OPC UA, serial and HTTPS instrument transports; not clinical interpretation."},
    {"id": "spatial", "name": "Spatial Computing and XR", "status": "3d-transform-plus-xr-vendor-plugin", "requirement": "headset-runtime-and-vendor-sdk", "description": "Right-handed 3D rigid transform composition plus vendor-plugin/HTTPS transports; headset runtime and spatial tracking remain vendor-specific."},
    {"id": "digital-twins", "name": "Digital Twins", "status": "state-snapshot-plus-live-device-transports", "requirement": "device-specific-telemetry-schema-and-sensor-commissioning", "description": "Persistent digital-twin state, timestamped snapshots and history plus MQTT, OPC UA, Modbus, serial and HTTPS device ingestion transports."},
    {"id": "bci", "name": "Brain-Computer Interfaces", "status": "offline-analysis-plus-serial-and-vendor-device-plugins", "requirement": "compatible-headset-protocol-and-vendor-sdk", "description": "Offline EEG band-power estimation plus serial/HTTPS/vendor plugin transports for compatible BCI devices; live streaming schemas and medical validation remain device-specific."},
    {"id": "edge-iot", "name": "Edge AI and IoT", "status": "telemetry-validation-plus-modbus-mqtt-opcua-serial-and-https", "requirement": "edge-hardware-network-and-device-commissioning", "description": "Validated ISO-8601 telemetry and finite numeric metrics plus Modbus TCP, MQTT, OPC UA, serial JSON and HTTPS device transports."},
    {"id": "nanotechnology", "name": "Nanotechnology and Advanced Materials", "status": "bragg-law-calculator-plus-lab-instrument-transports", "requirement": "validated-material-datasets-and-instrument-model-profiles", "description": "Bragg-law XRD d-spacing calculator plus generic SCPI/TCP, serial, Modbus, OPC UA and HTTPS instrument transports; not a material-property database."},
    {"id": "energy", "name": "Future Energy", "status": "basic-simulation-plus-industrial-protocol-drivers", "requirement": "engineering-models-and-plant-specific-safety-validation", "description": "Energy system modelling plus Modbus TCP, MQTT, OPC UA, SCPI/TCP and HTTPS transports for meters, controllers and test equipment."},
    {"id": "space", "name": "Space Technology", "status": "orbit-calculator-plus-telemetry-vendor-plugins", "requirement": "mission-datasets-and-authorized-ground-segment-interfaces", "description": "Ideal two-body circular Earth orbit estimates plus configurable HTTPS and vendor-plugin telemetry interfaces."},
    {"id": "advanced-computing", "name": "Neuromorphic and Photonic Computing", "status": "lif-neuron-and-photonic-mzi-simulators-plus-vendor-plugins", "requirement": "validated-specialist-models-and-device-specific-hardware-sdk", "description": "Discrete-time leaky integrate-and-fire neuron and ideal lossless Mach-Zehnder interferometer simulations plus generic transport/vendor-plugin interfaces for specialist equipment."},
]


def list_capabilities() -> list[Capability]:
    """Return independent copies of catalog entries."""
    return [item.copy() for item in CAPABILITIES]
