"""Capability roadmap. 'planned' means not yet implemented or integrated."""

from typing import TypedDict


class Capability(TypedDict):
    id: str
    name: str
    status: str
    requirement: str
    description: str


CAPABILITIES: list[Capability] = [
    {"id": "ai", "name": "Artificial Intelligence", "status": "implemented-foundation", "requirement": "local-or-optional-provider", "description": "Local echo provider and optional OpenAI Responses API adapter."},
    {"id": "agents", "name": "Autonomous Agents", "status": "implemented-foundation", "requirement": "model-provider-and-permissions", "description": "Synchronous allow-listed agent tools with approval checks, SQLite task history and persistent audit events."},
    {"id": "robotics", "name": "Robotics and Physical AI", "status": "bounded-robot-simulator", "requirement": "hardware-driver-for-physical-control", "description": "Bounded 2D motion simulation with distance, speed and heading limits; no physical device driver."},
    {"id": "quantum", "name": "Quantum Computing", "status": "local-statevector-simulator", "requirement": "optional-provider-account-for-hardware", "description": "Ideal noiseless statevector simulator for up to 12 qubits with H, X, Y, Z and CNOT gates."},
    {"id": "cybersecurity", "name": "Cybersecurity", "status": "defensive-baseline-only", "requirement": "local", "description": "Defensive security research and validation tools."},
    {"id": "biotech", "name": "Biotechnology and Bio-AI", "status": "planned", "requirement": "research-data-and-validated-tools", "description": "Research data workflows; not a clinical system."},
    {"id": "spatial", "name": "Spatial Computing and XR", "status": "planned", "requirement": "headset-and-vendor-sdk", "description": "Interfaces for supported XR runtimes."},
    {"id": "digital-twins", "name": "Digital Twins", "status": "state-snapshot-foundation", "requirement": "domain-models-and-optional-sensors", "description": "Models and simulations of connected systems."},
    {"id": "bci", "name": "Brain-Computer Interfaces", "status": "planned", "requirement": "compatible-device-and-sdk", "description": "Research adapters for compatible BCI devices."},
    {"id": "edge-iot", "name": "Edge AI and IoT", "status": "planned", "requirement": "edge-hardware-and-drivers", "description": "Local edge workloads and device connectors."},
    {"id": "nanotechnology", "name": "Nanotechnology and Advanced Materials", "status": "planned", "requirement": "research-data-and-simulation-tools", "description": "Research knowledge and simulation integrations."},
    {"id": "energy", "name": "Future Energy", "status": "basic-simulation", "requirement": "engineering-models-and-data", "description": "Energy system modelling and data adapters."},
    {"id": "space", "name": "Space Technology", "status": "planned", "requirement": "datasets-and-simulation-tools", "description": "Space data and mission simulation adapters."},
    {"id": "advanced-computing", "name": "Neuromorphic and Photonic Computing", "status": "planned", "requirement": "research-simulator-or-hardware", "description": "Research interfaces for emerging compute architectures."},
]


def list_capabilities() -> list[Capability]:
    """Return independent copies of catalog entries."""
    return [item.copy() for item in CAPABILITIES]
