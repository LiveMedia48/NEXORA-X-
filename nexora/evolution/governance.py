"""Evidence-gated technology and upgrade proposal lifecycle."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from nexora.storage.sqlite import store
_STAGES = {"discovered", "analyzed", "validated", "simulated", "approved", "integrated", "rejected", "deprecated"}
_ALLOWED = {"discovered": {"analyzed", "rejected"}, "analyzed": {"validated", "rejected"},
 "validated": {"simulated", "rejected"}, "simulated": {"approved", "rejected"},
 "approved": {"integrated", "rejected"}, "integrated": {"deprecated"}, "rejected": set(), "deprecated": set()}
_TAG = "nexora-evolution-event"

def _events(candidate_id: str) -> list[dict[str, Any]]:
    events = []
    for note in store.list_notes():
        if _TAG not in note.get("tags", []): continue
        try: event = json.loads(note["body"])
        except (ValueError, TypeError): continue
        if event.get("candidate_id") == candidate_id: events.append(event)
    return sorted(events, key=lambda item: item.get("sequence", 0))

def _append(event: dict[str, Any]) -> None:
    store.create_note("NEXORA-X evolution event", json.dumps(event, allow_nan=False),
                      [_TAG, f"candidate:{event['candidate_id']}"], datetime.now(timezone.utc).isoformat())

def create_candidate(name: str, description: str, maturity: str, proposer: str,
                     evidence: list[str] | None = None, risk_assessment: str = "") -> dict[str, Any]:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160: raise ValueError("name must contain 1 to 160 characters")
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 4000: raise ValueError("description must contain 1 to 4000 characters")
    if maturity not in {"available", "emerging", "research", "speculative"}: raise ValueError("unsupported maturity classification")
    if not isinstance(proposer, str) or not proposer.strip(): raise ValueError("proposer is required")
    refs = evidence or []
    if not isinstance(refs, list) or len(refs) > 30 or any(not isinstance(ref, str) or not ref.strip() or len(ref) > 500 for ref in refs):
        raise ValueError("evidence must be up to 30 non-empty source references")
    event = {"candidate_id": str(uuid4()), "sequence": 1, "stage": "discovered", "name": name.strip(),
        "description": description.strip(), "maturity": maturity, "proposer": proposer.strip(),
        "evidence": refs, "risk_assessment": risk_assessment[:4000], "actor": proposer.strip(),
        "reason": "candidate created", "timestamp": datetime.now(timezone.utc).isoformat()}
    _append(event)
    return event

def get_candidate(candidate_id: str) -> dict[str, Any] | None:
    events = _events(candidate_id)
    return events[-1] if events else None

def list_candidates(limit: int = 100) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for note in store.list_notes():
        if _TAG not in note.get("tags", []): continue
        try: event = json.loads(note["body"])
        except (ValueError, TypeError): continue
        cid = event.get("candidate_id")
        if cid and (cid not in latest or event.get("sequence", 0) > latest[cid].get("sequence", 0)): latest[cid] = event
    return sorted(latest.values(), key=lambda item: item.get("timestamp", ""), reverse=True)[:max(1, min(int(limit), 200))]

def transition_candidate(candidate_id: str, target: str, actor: str, reason: str,
                         evidence: list[str] | None = None, approver_role: str = "") -> dict[str, Any]:
    current = get_candidate(candidate_id)
    if current is None: raise KeyError("candidate not found")
    if target not in _STAGES or target not in _ALLOWED[current["stage"]]: raise ValueError(f"invalid lifecycle transition: {current['stage']} -> {target}")
    if not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
        raise ValueError("actor and a 5 to 500 character reason are required")
    supplied = evidence or []
    if target in {"validated", "simulated"} and not (current.get("evidence") or supplied):
        raise ValueError("independent evidence references are required before validation or simulation")
    if target in {"approved", "integrated"}:
        if approver_role != "admin": raise PermissionError("administrator approval is required")
        if actor.strip() == current["proposer"]: raise PermissionError("proposer cannot approve or integrate their own candidate")
    merged = list(dict.fromkeys(current.get("evidence", []) + supplied))
    event = {**current, "sequence": current["sequence"] + 1, "stage": target, "evidence": merged,
             "actor": actor.strip(), "reason": reason.strip(), "timestamp": datetime.now(timezone.utc).isoformat()}
    _append(event)
    return event
