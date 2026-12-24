"""Append-only research evidence registry with source provenance and reviewed claims."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from nexora.storage.sqlite import store

_SOURCE_TAG = "nexora-research-source"
_CLAIM_TAG = "nexora-research-claim"
_ASSESSMENT_TAG = "nexora-research-assessment"


def _owner(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError("owner_id must contain 1 to 160 characters")
    return value.strip()


def _records(owner: str, tag: str) -> list[dict[str, Any]]:
    output = []
    for note in store.list_notes():
        if tag not in note.get("tags", []) or f"owner:{owner}" not in note.get("tags", []):
            continue
        try:
            output.append(json.loads(note["body"]))
        except (ValueError, TypeError, KeyError):
            continue
    return output


def register_source(*, owner_id: str, title: str, url: str, publisher: str,
                    source_type: str, evidence_text: str,
                    published_at: str | None = None,
                    provenance: str = "user_supplied_source_record") -> dict[str, Any]:
    owner = _owner(owner_id)
    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        raise ValueError("title must contain 1 to 300 characters")
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("url must contain at most 2048 characters")
    parsed = urlparse(url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.fragment):
        raise ValueError("url must be an absolute HTTP(S) URL without credentials or fragment")
    if not isinstance(publisher, str) or not publisher.strip() or len(publisher) > 200:
        raise ValueError("publisher must contain 1 to 200 characters")
    if not isinstance(source_type, str) or not source_type.strip() or len(source_type) > 80:
        raise ValueError("source_type must contain 1 to 80 characters")
    if not isinstance(evidence_text, str) or not evidence_text.strip() or len(evidence_text) > 30000:
        raise ValueError("evidence_text must contain 1 to 30000 characters")
    if published_at is not None:
        try:
            datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            raise ValueError("published_at must be an ISO-8601 timestamp") from None
    if provenance not in {"user_supplied_source_record", "crossref_api", "arxiv_api"}:
        raise ValueError("unsupported research source provenance")
    digest = hashlib.sha256(evidence_text.strip().encode("utf-8")).hexdigest()
    if any(item.get("content_sha256") == digest for item in _records(owner, _SOURCE_TAG)):
        raise ValueError("identical evidence content is already registered for this user")
    record = {
        "source_id": str(uuid4()), "title": title.strip(), "url": url,
        "publisher": publisher.strip(), "source_type": source_type.strip().casefold(),
        "published_at": published_at,
        "accessed_at": datetime.now(timezone.utc).isoformat(),
        "content_sha256": digest, "evidence_text": evidence_text.strip(),
        "provenance": provenance,
    }
    store.create_note(
        "Research source: " + record["title"],
        json.dumps(record, ensure_ascii=False, allow_nan=False),
        [_SOURCE_TAG, f"owner:{owner}"], record["accessed_at"],
    )
    return {key: value for key, value in record.items() if key != "evidence_text"} | {
        "evidence_text_length": len(record["evidence_text"])
    }


def list_sources(*, owner_id: str, limit: int = 100) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 500))
    records = _records(owner, _SOURCE_TAG)
    records.sort(key=lambda item: item.get("accessed_at", ""), reverse=True)
    return [{key: value for key, value in item.items() if key != "evidence_text"}
            | {"evidence_text_length": len(item.get("evidence_text", ""))}
            for item in records[:bounded]]


def create_claim(*, owner_id: str, created_by: str, statement: str,
                 evidence: list[dict[str, str]]) -> dict[str, Any]:
    owner = _owner(owner_id)
    if not isinstance(created_by, str) or not created_by.strip() or len(created_by) > 160:
        raise ValueError("created_by must contain 1 to 160 characters")
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 4000:
        raise ValueError("statement must contain 1 to 4000 characters")
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 30:
        raise ValueError("a claim must reference 1 to 30 evidence sources")
    sources = {item["source_id"]: item for item in _records(owner, _SOURCE_TAG)}
    normalized = []
    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError("each evidence reference must be an object")
        source_id = item.get("source_id", "")
        stance = item.get("stance", "supports")
        if source_id not in sources:
            raise KeyError("evidence source does not exist in the current user's registry")
        if stance not in {"supports", "contradicts", "context"}:
            raise ValueError("evidence stance must be supports, contradicts or context")
        normalized.append({"source_id": source_id, "stance": stance})
    if len({item["source_id"] for item in normalized}) != len(normalized):
        raise ValueError("duplicate evidence source references are not allowed")
    publishers = sorted({sources[item["source_id"]]["publisher"].casefold()
                         for item in normalized})
    claim = {
        "claim_id": str(uuid4()), "statement": statement.strip(),
        "evidence": normalized, "evidence_count": len(normalized),
        "independent_publisher_count": len(publishers),
        "assessment_status": "unreviewed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": created_by.strip(),
    }
    store.create_note(
        "Research claim: " + claim["statement"][:160],
        json.dumps(claim, ensure_ascii=False, allow_nan=False),
        [_CLAIM_TAG, f"owner:{owner}"], claim["created_at"],
    )
    return claim


def assess_claim(*, owner_id: str, claim_id: str, reviewer_id: str,
                 status: str, rationale: str) -> dict[str, Any]:
    owner = _owner(owner_id)
    if status not in {"supported", "contradicted", "inconclusive"}:
        raise ValueError("status must be supported, contradicted or inconclusive")
    if not isinstance(rationale, str) or len(rationale.strip()) < 10 or len(rationale) > 4000:
        raise ValueError("rationale must contain 10 to 4000 characters")
    claims = {item.get("claim_id"): item for item in _records(owner, _CLAIM_TAG)}
    if claim_id not in claims:
        raise KeyError("research claim not found")
    claim = claims[claim_id]
    if reviewer_id == claim.get("created_by"):
        raise PermissionError("claim authors cannot review their own claims")
    assessment = {
        "assessment_id": str(uuid4()), "claim_id": claim_id, "status": status,
        "rationale": rationale.strip(), "reviewer_id": reviewer_id,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "evidence_count": claim["evidence_count"],
        "independent_publisher_count": claim["independent_publisher_count"],
        "limitations": ["Human review is recorded, not independently verified by NEXORA-X.",
                        "This assessment is not a legal, scientific or safety certification."],
    }
    store.create_note(
        "Research claim assessment: " + claim_id,
        json.dumps(assessment, ensure_ascii=False, allow_nan=False),
        [_ASSESSMENT_TAG, f"owner:{owner}"], assessment["reviewed_at"],
    )
    return assessment


def list_claims(*, owner_id: str, limit: int = 100) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 500))
    claims = _records(owner, _CLAIM_TAG)
    assessments = _records(owner, _ASSESSMENT_TAG)
    latest: dict[str, dict[str, Any]] = {}
    for item in assessments:
        current = latest.get(item["claim_id"])
        if current is None or item["reviewed_at"] > current["reviewed_at"]:
            latest[item["claim_id"]] = item
    claims.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    result = []
    for claim in claims[:bounded]:
        assessment = latest.get(claim["claim_id"])
        result.append({**claim,
                       "assessment_status": assessment["status"] if assessment else "unreviewed",
                       "latest_assessment": assessment})
    return result

def get_source(source_id: str, *, owner_id: str) -> dict[str, Any] | None:
    owner = _owner(owner_id)
    for item in _records(owner, _SOURCE_TAG):
        if item.get("source_id") == source_id:
            return item
    return None
