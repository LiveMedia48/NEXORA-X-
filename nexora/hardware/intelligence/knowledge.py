"""Versioned hardware profile knowledge base with atomic local persistence."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from .models import DeviceProfile


class HardwareKnowledgeBase:
    def __init__(self, path: str | Path | None = None):
        configured = path or os.getenv("NEXORA_HARDWARE_KB_PATH")
        self.path = Path(configured).expanduser() if configured else None
        self._lock = threading.RLock()
        self._profiles: dict[str, dict[str, Any]] = {}
        if self.path and self.path.exists():
            self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw.get("schema_version") != 1 or not isinstance(raw.get("profiles"), dict):
                raise ValueError("unsupported hardware knowledge base schema")
            self._profiles = raw["profiles"]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise RuntimeError("hardware knowledge base cannot be loaded") from exc

    def _persist(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".hardware-kb-", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"schema_version": 1, "profiles": self._profiles},
                          handle, ensure_ascii=False, indent=2, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def upsert(self, profile: DeviceProfile, *, verified: bool = False) -> dict[str, Any]:
        if not verified and profile.identification_status == "verified":
            raise PermissionError("verified status requires explicit verification")
        row = profile.to_dict()
        if not verified and row["identification_status"] == "verified":
            row["identification_status"] = "unverified"
        with self._lock:
            self._profiles[profile.profile_id] = row
            self._persist()
        return dict(row)

    def get(self, profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._profiles.get(profile_id)
            return dict(row) if row else None

    def list(self, limit: int = 200) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._lock:
            rows = sorted(self._profiles.values(), key=lambda item: item.get("updated_at", ""), reverse=True)
            return [dict(row) for row in rows[:limit]]

    def register_catalog_candidate(self, *, manufacturer: str, model: str,
                                   category: str, identifiers: dict[str, Any],
                                   source_url: str, source_title: str,
                                   protocols: list[str] | None = None) -> dict[str, Any]:
        from urllib.parse import urlparse
        if not all(isinstance(value, str) and value.strip()
                   for value in (manufacturer, model, category, source_title)):
            raise ValueError("manufacturer, model, category and source_title are required")
        parsed = urlparse(source_url)
        if parsed.scheme != "https" or not parsed.netloc or len(source_url) > 2048:
            raise ValueError("source_url must be an HTTPS documentation URL")
        if not isinstance(identifiers, dict) or len(json.dumps(identifiers, default=str)) > 4096:
            raise ValueError("identifiers must be a small JSON object")
        row = {
            "profile_id": DeviceProfile.stable_id("catalog", identifiers),
            "manufacturer": manufacturer.strip()[:160],
            "brand": manufacturer.strip()[:160],
            "model": model.strip()[:160],
            "category": category.strip()[:80],
            "hardware_revision": None,
            "firmware_version": None,
            "identifiers": dict(identifiers),
            "protocols": list(dict.fromkeys((protocols or [])[:32])),
            "capabilities": {},
            "evidence": [{"source": source_url, "source_title": source_title[:240],
                          "field": "catalog_entry", "value": model.strip()[:160],
                          "confidence": 0.5, "verified": False}],
            "confidence": 0.0,
            "identification_status": "catalog_candidate",
            "compatibility": {"status": "unverified", "requirements": []},
        }
        with self._lock:
            self._profiles[row["profile_id"]] = row
            self._persist()
        return dict(row)

    def verify(self, profile_id: str, *, operator: str, evidence_note: str) -> dict[str, Any]:
        if not operator.strip() or not evidence_note.strip():
            raise ValueError("operator and evidence_note are required")
        with self._lock:
            row = self._profiles.get(profile_id)
            if row is None:
                raise KeyError(profile_id)
            if not row.get("manufacturer") or not row.get("model"):
                raise ValueError("unknown profiles cannot be verified; add manufacturer/model evidence first")
            row["identification_status"] = "verified"
            row["confidence"] = max(float(row.get("confidence", 0.0)), 0.95)
            for evidence in row.get("evidence", []):
                evidence["verified"] = True
            row.setdefault("verification", []).append({"operator": operator[:100],
                                                        "evidence_note": evidence_note[:1000]})
            self._persist()
            return dict(row)
