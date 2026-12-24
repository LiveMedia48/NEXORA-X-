"""Future technology lifecycle and patent intelligence primitives.

This module stores evidence metadata only. It does not crawl patent offices,
provide legal opinions, establish freedom-to-operate, or certify technologies.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4


class TechnologyStage(StrEnum):
    DISCOVERED = "discovered"
    ANALYZED = "analyzed"
    VALIDATED = "validated"
    SIMULATED = "simulated"
    APPROVED = "approved"
    INTEGRATED = "integrated"
    DEPRECATED = "deprecated"
    REJECTED = "rejected"


class Maturity(StrEnum):
    AVAILABLE = "available"
    EMERGING = "emerging"
    RESEARCH = "research"
    SPECULATIVE = "speculative"


ALLOWED_TRANSITIONS: dict[TechnologyStage, set[TechnologyStage]] = {
    TechnologyStage.DISCOVERED: {TechnologyStage.ANALYZED, TechnologyStage.REJECTED},
    TechnologyStage.ANALYZED: {TechnologyStage.VALIDATED, TechnologyStage.REJECTED},
    TechnologyStage.VALIDATED: {TechnologyStage.SIMULATED, TechnologyStage.REJECTED},
    TechnologyStage.SIMULATED: {TechnologyStage.APPROVED, TechnologyStage.REJECTED},
    TechnologyStage.APPROVED: {TechnologyStage.INTEGRATED, TechnologyStage.REJECTED},
    TechnologyStage.INTEGRATED: {TechnologyStage.DEPRECATED},
    TechnologyStage.DEPRECATED: set(),
    TechnologyStage.REJECTED: set(),
}


def _clean_text(value: str, field: str, maximum: int = 500) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > maximum:
        raise ValueError(f"{field} must contain 1 to {maximum} characters")
    return cleaned


def _source_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("source_url must be an absolute HTTPS URL without credentials")
    return value


def create_technology_record(
    name: str, domain: str, maturity: str, description: str,
    source_url: str, evidence: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and create an auditable technology-discovery record."""
    try:
        maturity_value = Maturity(maturity)
    except ValueError as exc:
        raise ValueError("maturity must be available, emerging, research or speculative") from exc
    refs = [_clean_text(item, "evidence reference", 300) for item in (evidence or [])]
    if len(refs) > 30:
        raise ValueError("at most 30 evidence references are allowed")
    return {
        "id": str(uuid4()),
        "name": _clean_text(name, "name", 160),
        "domain": _clean_text(domain, "domain", 80).lower(),
        "maturity": maturity_value.value,
        "description": _clean_text(description, "description", 4000),
        "source_url": _source_url(source_url),
        "evidence": refs,
        "stage": TechnologyStage.DISCOVERED.value,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def transition_technology(
    record: dict[str, Any], target: str, actor: str,
    evidence: list[str] | None = None, approval_reference: str | None = None,
) -> dict[str, Any]:
    """Return a new lifecycle state; transitions are gated by evidence/approval."""
    try:
        current = TechnologyStage(record["stage"])
        next_stage = TechnologyStage(target)
    except (KeyError, ValueError) as exc:
        raise ValueError("unknown technology lifecycle stage") from exc
    if next_stage not in ALLOWED_TRANSITIONS[current]:
        raise ValueError(f"transition {current.value} -> {next_stage.value} is not allowed")
    refs = [_clean_text(item, "evidence reference", 300) for item in (evidence or [])]
    if next_stage in {TechnologyStage.VALIDATED, TechnologyStage.SIMULATED} and not refs:
        raise ValueError(f"{next_stage.value} requires at least one evidence reference")
    if next_stage == TechnologyStage.APPROVED and not _clean_text(approval_reference or "", "approval_reference", 200):
        raise ValueError("approved stage requires an approval_reference")
    if next_stage == TechnologyStage.INTEGRATED and not _clean_text(approval_reference or "", "approval_reference", 200):
        raise ValueError("integration requires an approval_reference")
    updated = dict(record)
    updated["stage"] = next_stage.value
    updated["updated_at"] = datetime.now(timezone.utc).isoformat()
    updated["last_transition"] = {
        "from": current.value, "to": next_stage.value,
        "actor": _clean_text(actor, "actor", 120),
        "evidence": refs,
        "approval_reference": approval_reference,
    }
    return updated


def create_patent_record(
    title: str, jurisdiction: str, filing_date: str, status: str,
    owner: str, source_url: str, application_number: str | None = None,
    publication_number: str | None = None, grant_number: str | None = None,
    priority_date: str | None = None, license_status: str = "unknown",
) -> dict[str, Any]:
    """Normalize patent metadata; term estimate is informational, not legal advice."""
    jurisdiction = _clean_text(jurisdiction, "jurisdiction", 2).upper()
    if len(jurisdiction) != 2 or not jurisdiction.isalpha():
        raise ValueError("jurisdiction must be a two-letter country/territory code")
    try:
        filed = date.fromisoformat(filing_date)
        priority = date.fromisoformat(priority_date) if priority_date else None
    except ValueError as exc:
        raise ValueError("filing_date and priority_date must use YYYY-MM-DD") from exc
    if filed > date.today():
        raise ValueError("filing_date cannot be in the future")
    valid_status = {"application", "published", "granted", "expired", "withdrawn", "unknown"}
    if status not in valid_status:
        raise ValueError(f"status must be one of {', '.join(sorted(valid_status))}")
    valid_license = {"licensed", "open", "unlicensed", "unknown"}
    if license_status not in valid_license:
        raise ValueError("license_status must be licensed, open, unlicensed or unknown")
    # A 20-year filing-date estimate is a common baseline in many jurisdictions;
    # actual term/adjustments/maintenance/priority rules require jurisdictional review.
    try:
        estimated_expiry = filed.replace(year=filed.year + 20).isoformat()
    except ValueError:  # leap-day filing
        estimated_expiry = filed.replace(year=filed.year + 20, day=28).isoformat()
    return {
        "id": str(uuid4()),
        "title": _clean_text(title, "title", 300),
        "jurisdiction": jurisdiction,
        "filing_date": filed.isoformat(),
        "priority_date": priority.isoformat() if priority else None,
        "estimated_expiry_date": estimated_expiry,
        "status": status,
        "owner": _clean_text(owner, "owner", 200),
        "source_url": _source_url(source_url),
        "application_number": application_number,
        "publication_number": publication_number,
        "grant_number": grant_number,
        "license_status": license_status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "assessment": {
            "freedom_to_operate": "not_assessed",
            "risk": "undetermined",
            "notice": "Patent metadata is not a legal opinion. A patent record does not prove enforceability, validity, infringement or freedom-to-operate.",
        },
    }


def assess_patent(record: dict[str, Any]) -> dict[str, Any]:
    """Produce conservative triage signals without making legal conclusions."""
    status = record.get("status", "unknown")
    license_status = record.get("license_status", "unknown")
    expiry = date.fromisoformat(record["estimated_expiry_date"])
    today = date.today()
    if status in {"expired", "withdrawn"} or expiry < today:
        signal = "check_official_register"
    elif status in {"granted", "published", "application"}:
        signal = "specialist_review_required"
    else:
        signal = "insufficient_status_data"
    return {
        "patent_id": record.get("id"),
        "status_signal": signal,
        "license_signal": license_status,
        "freedom_to_operate": "not_assessed",
        "estimated_expiry_date": record.get("estimated_expiry_date"),
        "limitations": [
            "The estimated expiry is a rough filing-date-plus-20-years baseline, not a jurisdiction-specific legal calculation.",
            "Priority claims, patent term adjustment, extensions, annuities, disclaimers, invalidation and national rules may change the result.",
            "A granted patent does not establish freedom-to-operate; claim scope and third-party rights require professional analysis.",
        ],
    }
