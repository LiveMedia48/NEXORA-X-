"""Driver engineering workflow: generate reviewable proposals, never auto-install."""
from __future__ import annotations
import ast
import hashlib
from typing import Any

_ALLOWED_OPERATIONS = {"identify", "status", "read", "stream", "write", "configure", "firmware_update"}


def create_driver_proposal(profile: dict[str, Any], protocol: str,
                           operations: list[str]) -> dict[str, Any]:
    if not protocol or len(protocol) > 80:
        raise ValueError("protocol must be a non-empty identifier")
    if not operations or len(operations) > 12 or any(item not in _ALLOWED_OPERATIONS for item in operations):
        raise ValueError("unsupported or excessive driver operations")
    if "write" in operations or "configure" in operations or "firmware_update" in operations:
        safety = "operator_review_and_device_specific_interlocks_required"
    else:
        safety = "read_only_candidate"
    profile_id = str(profile.get("profile_id", "unknown"))
    proposal = {
        "proposal_id": hashlib.sha256(f"{profile_id}:{protocol}:{','.join(sorted(operations))}".encode()).hexdigest()[:20],
        "device_profile_id": profile_id,
        "protocol": protocol,
        "operations": sorted(set(operations)),
        "status": "proposed_not_executable",
        "validation": {"static_analysis": "not_run", "unit_tests": "not_run",
                       "sandbox": "not_run", "hardware_in_loop": "not_run"},
        "safety_classification": safety,
        "approval_required": True,
        "production_enabled": False,
        "source_template": (
            'class ProposedAdapter:\n'
            '    """Untrusted starter: implement vendor-specific protocol after review."""\n'
            '    def identify(self, transport):\n'
            '        raise RuntimeError("Proposal is inert until a reviewed vendor implementation is supplied")\n'
        ),
        "note": "No driver was installed, imported or executed.",
    }
    ast.parse(proposal["source_template"])
    return proposal
