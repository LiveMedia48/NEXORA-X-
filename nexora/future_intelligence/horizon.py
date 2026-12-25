"""Extensible 50-year technology horizon registry.

This is a planning taxonomy, not a prediction that a technology will exist by a
particular year. Horizons are review windows; maturity and evidence must be
reassessed continuously. Unknown future technologies are supported as records
through the existing future-intelligence lifecycle API.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Iterable


class TechnologyMaturity(StrEnum):
    DEPLOYED = "deployed"
    EMERGING = "emerging"
    RESEARCH = "research"
    SPECULATIVE = "speculative"
    UNKNOWN = "unknown"


class RiskLevel(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class HorizonWindow:
    start_year: int
    end_year: int
    label: str
    planning_mode: str


@dataclass(frozen=True, slots=True)
class TechnologyConcept:
    id: str
    domain: str
    name: str
    maturity: TechnologyMaturity
    review_window: str
    description: str
    integration_surfaces: tuple[str, ...]
    dependencies: tuple[str, ...] = ()
    risk: RiskLevel = RiskLevel.MODERATE


# Dates indicate when to review readiness and prepare integration options. They
# are deliberately not launch dates or claims of scientific inevitability.
HORIZON_WINDOWS: tuple[HorizonWindow, ...] = (
    HorizonWindow(2026, 2030, "Foundation", "adopt validated capabilities; build adapters"),
    HorizonWindow(2031, 2035, "Convergence I", "pilot mature systems; expand simulation"),
    HorizonWindow(2036, 2040, "Convergence II", "reassess research breakthroughs and standards"),
    HorizonWindow(2041, 2045, "Long-range transition I", "integrate only independently validated systems"),
    HorizonWindow(2046, 2050, "Long-range transition II", "replace obsolete interfaces without core rewrites"),
    HorizonWindow(2051, 2055, "Frontier review I", "continuous horizon scanning; no assumed deployment"),
    HorizonWindow(2056, 2060, "Frontier review II", "evidence-led prototyping and standards adaptation"),
    HorizonWindow(2061, 2065, "Frontier review III", "re-evaluate emerging scientific paradigms"),
    HorizonWindow(2066, 2070, "Frontier review IV", "maintain technology and protocol neutrality"),
    HorizonWindow(2071, 2076, "Frontier review V", "open-ended discovery and compatibility planning"),
)


TECHNOLOGY_CATALOG: tuple[TechnologyConcept, ...] = (
    # Intelligence and computation
    TechnologyConcept("agi-research", "intelligence", "General-purpose AI and AGI research", TechnologyMaturity.RESEARCH, "2026-2035", "General-purpose reasoning, planning, tool use and scientific assistance; AGI is not assumed achieved.", ("model-adapter", "agent-runtime", "evaluation", "governance"), risk=RiskLevel.HIGH),
    TechnologyConcept("advanced-agent-swarms", "intelligence", "Collaborative autonomous agent systems", TechnologyMaturity.EMERGING, "2026-2040", "Coordinated agents with bounded permissions, provenance and human oversight.", ("agent-protocol", "workflow-dag", "policy-engine", "audit-log"), ("agi-research",), RiskLevel.HIGH),
    TechnologyConcept("continual-learning", "intelligence", "Continual and lifelong machine learning", TechnologyMaturity.RESEARCH, "2026-2045", "Incremental learning with drift detection, rollback and data governance.", ("training-pipeline", "model-registry", "evaluation", "data-lineage"), risk=RiskLevel.HIGH),
    TechnologyConcept("embodied-ai", "intelligence", "Embodied and physical AI", TechnologyMaturity.EMERGING, "2026-2040", "AI systems grounded in sensors, actuators, physical constraints and simulation.", ("robotics-adapter", "sensor-bus", "digital-twin", "safety-controller"), ("advanced-agent-swarms",), RiskLevel.CRITICAL),
    TechnologyConcept("neuromorphic-computing", "computing", "Neuromorphic and brain-inspired computing", TechnologyMaturity.RESEARCH, "2026-2045", "Event-driven, low-power computing inspired by neural systems.", ("compute-backend", "model-runtime", "hardware-driver", "benchmark"), risk=RiskLevel.MODERATE),
    TechnologyConcept("photonic-computing", "computing", "Optical and photonic computing", TechnologyMaturity.RESEARCH, "2026-2045", "Optical processing and interconnects for specialized compute workloads.", ("compute-backend", "optical-io", "compiler", "benchmark"), risk=RiskLevel.MODERATE),
    TechnologyConcept("quantum-computing", "computing", "Fault-tolerant and hybrid quantum computing", TechnologyMaturity.RESEARCH, "2026-2045", "Quantum processors and hybrid classical/quantum workflows, subject to useful error-corrected capability.", ("quantum-backend", "circuit-ir", "job-scheduler", "noise-model"), risk=RiskLevel.HIGH),
    TechnologyConcept("quantum-networking", "computing", "Quantum communication and networking", TechnologyMaturity.RESEARCH, "2031-2055", "Quantum links, repeaters, memories and entanglement distribution.", ("network-transport", "key-management", "quantum-device-adapter"), risk=RiskLevel.HIGH),
    TechnologyConcept("post-silicon-compute", "computing", "Beyond-silicon and alternative computing", TechnologyMaturity.SPECULATIVE, "2036-2076", "Future compute substrates such as molecular, spintronic, reversible or other yet-to-be-standardized paradigms.", ("compute-backend", "compiler-ir", "benchmark", "device-discovery"), risk=RiskLevel.MODERATE),
    TechnologyConcept("in-memory-compute", "computing", "In-memory and analog computing", TechnologyMaturity.RESEARCH, "2026-2040", "Compute architectures that reduce data movement using memory or analog primitives.", ("compute-backend", "precision-profile", "benchmark"), risk=RiskLevel.MODERATE),
    # Robotics, devices and networks
    TechnologyConcept("humanoid-robotics", "robotics", "General-purpose humanoid robotics", TechnologyMaturity.EMERGING, "2026-2045", "Mobile manipulation, perception and task execution with verified safety envelopes.", ("robotics-adapter", "motion-planner", "safety-controller", "digital-twin"), ("embodied-ai",), RiskLevel.CRITICAL),
    TechnologyConcept("robot-swarms", "robotics", "Swarm and cooperative robotics", TechnologyMaturity.RESEARCH, "2031-2055", "Distributed coordination of multiple robots, drones or autonomous machines.", ("swarm-protocol", "fleet-manager", "simulation", "safety-controller"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("soft-biohybrid-robots", "robotics", "Soft, bio-inspired and biohybrid robotics", TechnologyMaturity.RESEARCH, "2036-2076", "Compliant, adaptive and potentially biologically integrated robotic systems.", ("robotics-adapter", "biomaterial-profile", "sensor-bus", "safety-controller"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("autonomous-mobility", "mobility", "Autonomous ground, air, sea and subsea mobility", TechnologyMaturity.EMERGING, "2026-2045", "Autonomous vehicles and uncrewed platforms with geofencing and operational safety.", ("vehicle-adapter", "navigation", "fleet-manager", "simulation"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("6g-7g-networks", "networks", "6G, 7G and future integrated networks", TechnologyMaturity.RESEARCH, "2026-2055", "Terrestrial, non-terrestrial, sensing-aware and AI-managed network generations.", ("network-adapter", "radio-intelligence", "identity", "telemetry"), risk=RiskLevel.HIGH),
    TechnologyConcept("internet-of-things-next", "networks", "Ambient and pervasive intelligent IoT", TechnologyMaturity.EMERGING, "2026-2045", "Large-scale low-power sensing, ambient intelligence and interoperable device fabrics.", ("device-discovery", "event-bus", "digital-twin", "policy-engine"), risk=RiskLevel.HIGH),
    TechnologyConcept("brain-computer-interfaces", "neurotechnology", "Non-invasive and implanted brain-computer interfaces", TechnologyMaturity.RESEARCH, "2026-2055", "Neural signal acquisition and decoding with strict consent, privacy and clinical boundaries.", ("neural-signal-adapter", "signal-processing", "consent-ledger", "clinical-validation"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("neuroprosthetics", "neurotechnology", "Adaptive neuroprosthetics and sensory restoration", TechnologyMaturity.RESEARCH, "2031-2060", "Assistive interfaces linking neural signals with validated prosthetic or sensory systems.", ("neural-signal-adapter", "device-control", "clinical-validation"), ("brain-computer-interfaces",), RiskLevel.CRITICAL),
    TechnologyConcept("spatial-computing", "spatial", "Spatial computing, AR, VR, MR and holographic interfaces", TechnologyMaturity.EMERGING, "2026-2045", "Persistent spatial interfaces, real-time mapping and collaborative mixed reality.", ("spatial-runtime", "scene-graph", "tracking-adapter", "digital-twin"), risk=RiskLevel.MODERATE),
    # Biology, medicine and materials
    TechnologyConcept("synthetic-biology", "biotechnology", "Synthetic biology and programmable biofoundries", TechnologyMaturity.RESEARCH, "2026-2055", "Computational design and controlled automation of biological systems.", ("bioinformatics", "lab-instrument-adapter", "workflow-provenance", "biosafety-gate"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("precision-medicine", "biotechnology", "Precision, personalized and predictive medicine", TechnologyMaturity.EMERGING, "2026-2045", "Evidence-based integration of molecular, clinical and longitudinal data.", ("clinical-data-adapter", "privacy-layer", "validated-model-registry"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("regenerative-medicine", "biotechnology", "Regenerative medicine, tissue engineering and organoids", TechnologyMaturity.RESEARCH, "2031-2060", "Research systems for tissue models, repair and organoid-based studies.", ("lab-instrument-adapter", "bioinformatics", "simulation", "biosafety-gate"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("xenotransplantation", "biotechnology", "Advanced transplantation and xenobiology", TechnologyMaturity.RESEARCH, "2036-2076", "Research on cross-species tissue compatibility and engineered biological systems.", ("clinical-data-adapter", "bioinformatics", "biosafety-gate"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("molecular-nanotechnology", "materials", "Molecular nanotechnology and nanoscale manufacturing", TechnologyMaturity.SPECULATIVE, "2041-2076", "Long-range research into precise nanoscale fabrication and molecular machines.", ("materials-simulation", "instrument-adapter", "safety-case"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("programmable-materials", "materials", "Programmable, self-healing and 4D materials", TechnologyMaturity.RESEARCH, "2031-2060", "Materials that change properties or geometry in response to stimuli.", ("materials-db", "simulation", "sensor-adapter", "manufacturing-adapter"), risk=RiskLevel.HIGH),
    TechnologyConcept("advanced-manufacturing", "materials", "Autonomous, additive and in-space manufacturing", TechnologyMaturity.EMERGING, "2026-2055", "AI-assisted fabrication, advanced additive processes and remote manufacturing.", ("cad-cam-adapter", "robotics-adapter", "materials-db", "quality-control"), risk=RiskLevel.HIGH),
    # Energy, climate and environment
    TechnologyConcept("fusion-energy", "energy", "Controlled fusion energy systems", TechnologyMaturity.RESEARCH, "2031-2060", "Fusion research, plant telemetry, plasma simulation and safety monitoring.", ("energy-simulator", "plant-telemetry", "safety-controller"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("advanced-fission", "energy", "Advanced fission, microreactors and modular nuclear systems", TechnologyMaturity.RESEARCH, "2026-2055", "Monitoring and simulation for licensed nuclear energy systems.", ("energy-simulator", "plant-telemetry", "safety-case"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("grid-scale-storage", "energy", "Solid-state, flow, sodium, metal-air and future storage", TechnologyMaturity.EMERGING, "2026-2045", "Battery and grid storage chemistry monitoring, degradation models and dispatch.", ("battery-management-adapter", "grid-simulator", "telemetry"), risk=RiskLevel.HIGH),
    TechnologyConcept("space-based-energy", "energy", "Space-based solar power and orbital energy systems", TechnologyMaturity.SPECULATIVE, "2041-2076", "Long-horizon concepts for orbital energy collection and transmission.", ("spacecraft-adapter", "energy-simulator", "safety-case"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("carbon-removal", "climate", "Carbon capture, removal and atmospheric monitoring", TechnologyMaturity.EMERGING, "2026-2045", "Measurement, reporting, verification and simulation for carbon management.", ("environmental-sensor", "process-adapter", "provenance-ledger"), risk=RiskLevel.HIGH),
    TechnologyConcept("climate-intervention-research", "climate", "Climate intervention and geoengineering research", TechnologyMaturity.SPECULATIVE, "2036-2076", "Evidence review and modelling of proposed climate interventions; no autonomous deployment.", ("earth-system-model", "risk-assessment", "governance-gate"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("ocean-restoration", "environment", "Ocean intelligence, restoration and autonomous monitoring", TechnologyMaturity.RESEARCH, "2026-2055", "Ocean sensing, marine digital twins and environmental robotics.", ("marine-sensor", "underwater-robotics", "digital-twin"), risk=RiskLevel.HIGH),
    # Space, fundamental science and infrastructure
    TechnologyConcept("space-robotics", "space", "Orbital servicing, space robotics and in-space assembly", TechnologyMaturity.RESEARCH, "2026-2055", "Robotic inspection, repair, assembly and logistics for space infrastructure.", ("spacecraft-adapter", "robotics-adapter", "orbital-simulator", "safety-case"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("lunar-mars-infrastructure", "space", "Lunar, Martian and off-world infrastructure", TechnologyMaturity.SPECULATIVE, "2036-2076", "Long-range habitat, resource utilization and autonomous infrastructure research.", ("mission-simulator", "robotics-adapter", "life-support-monitor"), risk=RiskLevel.CRITICAL),
    TechnologyConcept("asteroid-resource-research", "space", "Asteroid resource prospecting and space resource utilization", TechnologyMaturity.SPECULATIVE, "2041-2076", "Remote sensing, robotic prospecting and mission simulation.", ("orbital-simulator", "robotics-adapter", "materials-db"), risk=RiskLevel.HIGH),
    TechnologyConcept("interstellar-research", "space", "Interstellar probes and ultra-long-duration missions", TechnologyMaturity.SPECULATIVE, "2051-2076", "Research tooling for autonomous probes, communications and long-duration reliability.", ("mission-simulator", "fault-tolerant-runtime", "deep-space-network-adapter"), risk=RiskLevel.HIGH),
    TechnologyConcept("earth-system-digital-twins", "science", "Planetary and Earth-system digital twins", TechnologyMaturity.RESEARCH, "2026-2055", "Coupled models for climate, ecosystems, infrastructure and resource systems.", ("simulation-engine", "geospatial-data", "sensor-ingestion", "uncertainty-model"), risk=RiskLevel.HIGH),
    TechnologyConcept("fundamental-sensors", "science", "Quantum, gravimetric and precision sensing", TechnologyMaturity.RESEARCH, "2026-2055", "High-sensitivity measurement for navigation, materials, geoscience and research.", ("sensor-adapter", "calibration-registry", "signal-processing"), risk=RiskLevel.MODERATE),
    TechnologyConcept("digital-identity-trust", "infrastructure", "Post-quantum identity, provenance and verifiable computation", TechnologyMaturity.EMERGING, "2026-2045", "Cryptographic agility, verifiable data lineage and privacy-preserving computation.", ("crypto-provider", "identity-provider", "audit-ledger", "policy-engine"), risk=RiskLevel.HIGH),
    TechnologyConcept("human-machine-symbiosis", "human-computer", "Advanced human-machine collaboration and assistive intelligence", TechnologyMaturity.RESEARCH, "2031-2076", "Adaptive interfaces and assistive systems with user control and consent.", ("interaction-adapter", "accessibility", "consent-ledger", "privacy-layer"), risk=RiskLevel.HIGH),
    TechnologyConcept("unknown-future-paradigms", "cross-domain", "Unclassified future scientific and technological paradigms", TechnologyMaturity.UNKNOWN, "2026-2076", "Reserved extension point for discoveries not yet named or classified; add evidence before assigning capabilities.", ("capability-schema", "plugin-manifest", "sandbox", "evaluation", "governance-gate"), risk=RiskLevel.HIGH),
)


def list_horizon_windows() -> list[dict[str, object]]:
    """Return serializable planning windows covering 2026 through 2076."""
    return [asdict(window) for window in HORIZON_WINDOWS]


def list_technology_concepts(
    domain: str | None = None,
    maturity: str | None = None,
    review_window: str | None = None,
) -> list[dict[str, object]]:
    """Return a filtered, serializable copy of the technology taxonomy."""
    selected: Iterable[TechnologyConcept] = TECHNOLOGY_CATALOG
    if domain:
        selected = (item for item in selected if item.domain == domain.lower())
    if maturity:
        try:
            maturity_value = TechnologyMaturity(maturity)
        except ValueError as exc:
            raise ValueError(f"unknown maturity: {maturity}") from exc
        selected = (item for item in selected if item.maturity == maturity_value)
    if review_window:
        selected = (item for item in selected if item.review_window == review_window)
    return [
        {
            **asdict(item),
            "maturity": item.maturity.value,
            "risk": item.risk.value,
            "integration_surfaces": list(item.integration_surfaces),
            "dependencies": list(item.dependencies),
        }
        for item in selected
    ]


def get_technology_concept(technology_id: str) -> dict[str, object] | None:
    """Find a catalogue entry by stable ID."""
    for item in TECHNOLOGY_CATALOG:
        if item.id == technology_id:
            return {
                **asdict(item),
                "maturity": item.maturity.value,
                "risk": item.risk.value,
                "integration_surfaces": list(item.integration_surfaces),
                "dependencies": list(item.dependencies),
            }
    return None
