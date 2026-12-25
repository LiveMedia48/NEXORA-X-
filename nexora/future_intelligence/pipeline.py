"""Evidence provenance, technology discovery and patent-ingestion contracts."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlparse
from uuid import uuid4

from nexora.storage.sqlite import store

_TAG = "nexora-future-evidence-v1"
_DISCOVERY_TAG = "nexora-future-discovery-v1"


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(tag: str, prefix: str, item: dict[str, Any]) -> None:
    body = json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    store.create_note(prefix + item["id"], body, [tag, f"id:{item['id']}"], item["timestamp"])


def _read(tag: str, prefix: str) -> list[dict[str, Any]]:
    values = []
    for row in store.list_notes(prefix):
        if tag not in row.get("tags", []):
            continue
        try:
            item = json.loads(row["body"])
        except (KeyError, TypeError, json.JSONDecodeError):
            continue
        if isinstance(item, dict):
            values.append(item)
    return values


def create_evidence(source_url: str, title: str, publisher: str, evidence_type: str,
                    content: str = "", claimed_sha256: str | None = None,
                    technology_id: str | None = None) -> dict[str, Any]:
    parsed = urlparse(source_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.fragment):
        raise ValueError("source_url must be an absolute HTTPS URL without credentials or fragment")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", parsed.hostname):
        raise ValueError("source hostname is invalid")
    if not 1 <= len(title.strip()) <= 300 or not 1 <= len(publisher.strip()) <= 160:
        raise ValueError("title and publisher are required")
    if evidence_type not in {"paper", "patent", "standard", "dataset", "benchmark", "official_release", "other"}:
        raise ValueError("unsupported evidence_type")
    if len(content.encode("utf-8")) > 20000:
        raise ValueError("evidence excerpt exceeds 20 KiB")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest() if content else None
    if claimed_sha256 and not re.fullmatch(r"[0-9a-fA-F]{64}", claimed_sha256):
        raise ValueError("claimed_sha256 must be a 64-character hexadecimal digest")
    match = bool(claimed_sha256 and digest and digest.casefold() == claimed_sha256.casefold())
    item = {"id": str(uuid4()), "source_url": source_url, "title": title.strip(),
            "publisher": publisher.strip(), "evidence_type": evidence_type,
            "technology_id": technology_id, "excerpt": content, "content_sha256": digest,
            "claimed_sha256": claimed_sha256, "fingerprint_match": match if claimed_sha256 else None,
            "verification_status": "pending_human_source_review",
            "source_verified": False, "timestamp": _timestamp(),
            "provenance": {"ingestion": "operator_supplied", "url_checked": "https_scheme_and_syntax_only",
                           "content_hash": "sha256" if digest else "not_available"}}
    _append(_TAG, "NEXORA future evidence:", item)
    return item


def list_evidence(technology_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    items = _read(_TAG, "NEXORA future evidence:")
    if technology_id:
        items = [x for x in items if x.get("technology_id") == technology_id]
    return sorted(items, key=lambda x: x["timestamp"], reverse=True)[:limit]


def review_evidence(evidence_id: str, reviewer: str, decision: str, note: str) -> dict[str, Any]:
    if decision not in {"verified", "rejected"}:
        raise ValueError("decision must be verified or rejected")
    if not reviewer.strip() or len(note.strip()) < 5:
        raise ValueError("reviewer and a meaningful review note are required")
    current = next((x for x in _read(_TAG, "NEXORA future evidence:") if x["id"] == evidence_id), None)
    if current is None:
        raise KeyError("evidence not found")
    updated = {**current, "id": str(uuid4()), "evidence_id": evidence_id,
               "verification_status": decision, "source_verified": decision == "verified",
               "review": {"reviewer": reviewer[:120], "note": note[:1000], "timestamp": _timestamp()},
               "timestamp": _timestamp()}
    _append(_TAG, "NEXORA future evidence:", updated)
    return updated


def assess_maturity(technology_id: str, maturity: str) -> dict[str, Any]:
    if maturity not in {"available", "emerging", "research", "speculative"}:
        raise ValueError("unsupported maturity")
    evidence = list_evidence(technology_id, 500)
    verified = [x for x in evidence if x.get("source_verified")]
    return {"technology_id": technology_id, "declared_maturity": maturity,
            "evidence_count": len(evidence), "verified_evidence_count": len(verified),
            "assessment_confidence": "low" if len(verified) < 2 else "moderate",
            "gate": "insufficient_verified_evidence" if len(verified) < 2 else "human_review_required",
            "limitations": ["Evidence count is not scientific validation.",
                            "Source verification is a recorded human review, not a cryptographic proof of truth."]}


class TechnologyDiscoveryProvider(Protocol):
    """Adapter contract for Crossref, arXiv, patent offices and curated feeds."""
    def discover(self, query: str, limit: int = 10) -> list[dict[str, Any]]: ...


class PatentIntelligenceProvider(Protocol):
    """Adapter contract; implementations must preserve authoritative source identifiers."""
    def ingest(self, query: str, limit: int = 10) -> list[dict[str, Any]]: ...


def record_discovery(provider: str, query: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    if not 1 <= len(provider.strip()) <= 100 or not 1 <= len(query.strip()) <= 500:
        raise ValueError("provider and query are required")
    if not isinstance(results, list) or len(results) > 50:
        raise ValueError("results must be a list of at most 50 records")
    item = {"id": str(uuid4()), "provider": provider.strip(), "query": query.strip(),
            "results": results, "result_count": len(results), "timestamp": _timestamp(),
            "status": "discovered_unverified"}
    _append(_DISCOVERY_TAG, "NEXORA future discovery:", item)
    return item


def dynamic_roadmap(technology_records: list[dict[str, Any]]) -> dict[str, Any]:
    domains: dict[str, dict[str, int]] = {}
    for item in technology_records:
        domain = str(item.get("domain", "uncategorized"))[:80]
        bucket = domains.setdefault(domain, {"discovered": 0, "validated": 0, "approved": 0, "integrated": 0})
        stage = str(item.get("stage", "discovered"))
        if stage in bucket:
            bucket[stage] += 1
    priorities = sorted(domains, key=lambda d: (
        domains[d]["validated"] + domains[d]["approved"] + domains[d]["integrated"],
        domains[d]["discovered"]), reverse=True)
    return {"generated_at": _timestamp(), "source": "workspace_technology_records",
            "domains": domains, "priority_order": priorities,
            "horizon": "rolling_5_year_research_window",
            "notice": "Adaptive portfolio view, not a prediction or automatic adoption decision."}
