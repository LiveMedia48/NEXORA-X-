"""Explicit, append-only workspace memory with lexical recall and provenance."""
from __future__ import annotations
import json, math, re
from datetime import datetime, timezone
from typing import Any
from nexora.storage.sqlite import store
_TAG = "nexora-memory"
_TOKEN = re.compile(r"[a-z0-9_]{2,}", re.IGNORECASE)
_MAX_CONTENT = 20_000

def _tokens(value: str) -> list[str]:
    return _TOKEN.findall(value.casefold())

def remember(content: str, *, owner_id: str, title: str = "Memory", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip() or len(content) > _MAX_CONTENT:
        raise ValueError("content must contain 1 to 20000 characters")
    if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
        raise ValueError("owner_id must contain 1 to 160 characters")
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise ValueError("title must contain 1 to 200 characters")
    metadata = metadata or {}
    if not isinstance(metadata, dict) or len(metadata) > 20:
        raise ValueError("metadata must be an object with at most 20 keys")
    forbidden = ("password", "secret", "token", "api_key", "credential", "private_key")
    def has_secret(value: Any) -> bool:
        if isinstance(value, dict):
            return any(any(term in str(k).casefold() for term in forbidden) or has_secret(v) for k, v in value.items())
        if isinstance(value, list):
            return any(has_secret(v) for v in value)
        return False
    if has_secret(metadata):
        raise ValueError("memory metadata must not contain secrets or credentials")
    body = json.dumps({"owner_id": owner_id, "content": content.strip(), "metadata": metadata}, ensure_ascii=False, allow_nan=False)
    return store.create_note(title.strip(), body, [_TAG, f"owner:{owner_id}"], datetime.now(timezone.utc).isoformat())

def recall(query: str, *, owner_id: str, limit: int = 10) -> list[dict[str, Any]]:
    if not isinstance(query, str) or len(query) > 1000:
        raise ValueError("query must contain at most 1000 characters")
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("owner_id is required")
    bounded = max(1, min(int(limit), 50))
    terms = set(_tokens(query))
    if not terms:
        return []
    candidates = []
    for note in store.list_notes():
        tags = note.get("tags", [])
        if _TAG not in tags or f"owner:{owner_id}" not in tags:
            continue
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        content = payload.get("content", "")
        words = _tokens(note.get("title", "") + " " + content)
        counts = {word: words.count(word) for word in terms if word in words}
        if not counts:
            continue
        length_norm = 0.5 + 0.5 * min(3.0, len(words) / 120.0)
        score = sum(1.0 + math.log1p(count) for count in counts.values()) / length_norm
        candidates.append({"memory_id": note["id"], "title": note["title"], "content": content,
            "metadata": payload.get("metadata", {}), "created_at": note["created_at"],
            "score": round(score, 4), "source": "workspace_research_notes"})
    return sorted(candidates, key=lambda item: (item["score"], item["created_at"]), reverse=True)[:bounded]

def list_memories(*, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
    bounded = max(1, min(int(limit), 100))
    result = []
    for note in store.list_notes():
        tags = note.get("tags", [])
        if _TAG not in tags or f"owner:{owner_id}" not in tags:
            continue
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        result.append({"memory_id": note["id"], "title": note["title"], "content": payload.get("content", ""),
                       "metadata": payload.get("metadata", {}), "created_at": note["created_at"]})
        if len(result) >= bounded:
            break
    return result
