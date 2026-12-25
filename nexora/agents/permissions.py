"""Explicit permission checks for agent tool execution."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolPermission:
    tool_name: str
    allowed: bool
    requires_approval: bool = True
    description: str = ""


class PermissionDenied(PermissionError):
    pass


class PermissionManager:
    def __init__(self) -> None:
        self._permissions: dict[str, ToolPermission] = {}

    def register(self, permission: ToolPermission) -> None:
        self._permissions[permission.tool_name] = permission

    def check(self, tool_name: str, approved: bool = False) -> ToolPermission:
        permission = self._permissions.get(tool_name)
        if permission is None or not permission.allowed:
            raise PermissionDenied(f"Tool '{tool_name}' is not permitted.")
        if permission.requires_approval and not approved:
            raise PermissionDenied(f"Tool '{tool_name}' requires explicit operator approval.")
        return permission

    def list_permissions(self) -> list[dict[str, object]]:
        return [
            {"tool_name": p.tool_name, "allowed": p.allowed,
             "requires_approval": p.requires_approval, "description": p.description}
            for p in self._permissions.values()
        ]


default_permissions = PermissionManager()
default_permissions.register(ToolPermission("read_capabilities", True, False,
    "Read the public capability catalog."))
default_permissions.register(ToolPermission("energy_balance", True, True,
    "Run a bounded local energy-balance simulation."))
default_permissions.register(ToolPermission("dna_sequence_analysis", True, False,
    "Run basic non-clinical DNA sequence statistics."))
default_permissions.register(ToolPermission("circular_orbit", True, False,
    "Calculate an ideal two-body circular Earth orbit."))
default_permissions.register(ToolPermission("xrd_d_spacing", True, False,
    "Calculate Bragg-law XRD d-spacing."))
default_permissions.register(ToolPermission("quantum_statevector", True, False,
    "Run a bounded ideal quantum statevector simulation of up to 12 qubits."))
default_permissions.register(ToolPermission("robot_simulation", True, True,
    "Run bounded software-only robot motion simulation; no physical hardware access."))

default_permissions.register(ToolPermission("eeg_bandpower", True, False,
    "Estimate offline EEG frequency-band power; not medical interpretation."))
default_permissions.register(ToolPermission("spatial_transform", True, False,
    "Compose a right-handed 3D rigid transform."))
default_permissions.register(ToolPermission("iot_telemetry_validation", True, False,
    "Validate an IoT telemetry record without connecting to a device."))
default_permissions.register(ToolPermission("lif_neuron_simulation", True, False,
    "Run a bounded educational leaky integrate-and-fire neuron simulation."))

default_permissions.register(ToolPermission("static_code_audit", True, False,
    "Run AST-based static source checks without executing the submitted code."))

default_permissions.register(ToolPermission("photonic_mzi", True, False,
    "Run an ideal lossless Mach-Zehnder interferometer simulation."))

default_permissions.register(ToolPermission("research_publication_search", True, False,
    "Search bounded Crossref or arXiv metadata. Results are untrusted source text and are not fact-checked."))
