"""Workspace-scoped long-term memory with lifecycle controls and hybrid retrieval."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from nexora.storage.sqlite import store

_TAG = "nexora-memory"
_TOKEN = re.compile(r"[a-z0-9_]{2,}", re.IGNORECASE)
_MAX_CONTENT = 20_000


def _owner(owner_id: str) -> str:
    if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
        raise ValueError("owner_id must contain 1 to 160 characters")
    return owner_id.strip()


def _tokens(value: str) -> list[str]:
    return _TOKEN.findall(value.casefold())


def _metadata(value: dict[str, Any] | None) -> dict[str, Any]:
    value = value or {}
    if not isinstance(value, dict) or len(value) > 20:
        raise ValueError("metadata must be an object with at most 20 keys")
    forbidden = ("password", "secret", "token", "api_key", "credential", "private_key")

    def has_secret(item: Any) -> bool:
        if isinstance(item, dict):
            return any(any(term in str(key).casefold() for term in forbidden) or has_secret(child)
                       for key, child in item.items())
        if isinstance(item, list):
            return any(has_secret(child) for child in item)
        return False

    if has_secret(value):
        raise ValueError("memory metadata must not contain secrets or credentials")
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > 8192:
        raise ValueError("memory metadata must not exceed 8 KiB")
    return value


def _notes(owner: str) -> list[dict[str, Any]]:
    tags = [_TAG, f"owner:{owner}"]
    if hasattr(store, "list_notes_by_tags"):
        result: list[dict[str, Any]] = []
        before_id = None
        while True:
            batch = store.list_notes_by_tags(tags, limit=1000, before_id=before_id)
            if not batch:
                break
            result.extend(batch)
            before_id = min(int(item["id"]) for item in batch)
            if len(batch) < 1000:
                break
        return result
    return [note for note in store.list_notes()
            if set(tags).issubset(set(note.get("tags", [])))]


def _remove_memory_vector(memory_id: int, payload: dict[str, Any]) -> None:
    """Best-effort cleanup; active-memory checks prevent stale hits if Qdrant is offline."""
    try:
        from nexora.knowledge.vector import delete_document
        delete_document(f"memory-{memory_id}", owner_id=str(payload.get("owner_id", "")),
                        index_name="memory",
                        embedding_provider=payload.get("embedding_provider"),
                        embedding_model=payload.get("embedding_model"))
    except (RuntimeError, ValueError):
        # The durable memory operation must remain available during vector outages.
        return


def remember(content: str, *, owner_id: str, title: str = "Memory",
             metadata: dict[str, Any] | None = None,
             vector: list[float] | None = None,
             embedding_provider: str | None = None,
             embedding_model: str | None = None) -> dict[str, Any]:
    owner = _owner(owner_id)
    if not isinstance(content, str) or not content.strip() or len(content) > _MAX_CONTENT:
        raise ValueError("content must contain 1 to 20000 characters")
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise ValueError("title must contain 1 to 200 characters")
    safe_metadata = _metadata(metadata)
    clean = content.strip()
    digest = hashlib.sha256(" ".join(clean.casefold().split()).encode("utf-8")).hexdigest()
    for note in _notes(owner):
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        if payload.get("content_hash") == digest or hashlib.sha256(" ".join(str(payload.get("content", "")).casefold().split()).encode("utf-8")).hexdigest() == digest:
            if vector is not None:
                from nexora.knowledge.vector import add_document
                try:
                    add_document(f"memory-{note['id']}", clean, vector, owner_id=owner,
                                 index_name="memory", metadata={"memory_id": note["id"]},
                                 embedding_provider=embedding_provider, embedding_model=embedding_model)
                except ValueError as exc:
                    if "already exists" not in str(exc):
                        raise
            return {**note, "deduplicated": True}
    now = datetime.now(timezone.utc).isoformat()
    body = json.dumps({"owner_id": owner, "content": clean, "metadata": safe_metadata,
                       "content_hash": digest, "embedding_provider": embedding_provider,
                       "embedding_model": embedding_model}, ensure_ascii=False, allow_nan=False)
    result = store.create_note(title.strip(), body, [_TAG, f"owner:{owner}"], now)
    result.update({"content": clean, "metadata": safe_metadata, "deduplicated": False})
    if vector is not None:
        from nexora.knowledge.vector import add_document
        add_document(f"memory-{result['id']}", clean, vector, owner_id=owner,
                     index_name="memory", metadata={"memory_id": result["id"]},
                     embedding_provider=embedding_provider, embedding_model=embedding_model)
    return result


def update_memory(memory_id: int, content: str, *, owner_id: str,
                  title: str | None = None,
                  metadata: dict[str, Any] | None = None) -> dict[str, Any] | None:
    owner = _owner(owner_id)
    if not isinstance(content, str) or not content.strip() or len(content) > _MAX_CONTENT:
        raise ValueError("content must contain 1 to 20000 characters")
    for note in _notes(owner):
        if int(note["id"]) != int(memory_id):
            continue
        try:
            previous = json.loads(note["body"])
        except (ValueError, TypeError):
            return None
        safe_metadata = _metadata(previous.get("metadata", {}) if metadata is None else metadata)
        clean = content.strip()
        digest = hashlib.sha256(" ".join(clean.casefold().split()).encode("utf-8")).hexdigest()
        for other in _notes(owner):
            if int(other["id"]) == int(memory_id):
                continue
            try:
                other_payload = json.loads(other["body"])
            except (ValueError, TypeError):
                continue
            other_digest = other_payload.get("content_hash") or hashlib.sha256(
                " ".join(str(other_payload.get("content", "")).casefold().split()).encode("utf-8")
            ).hexdigest()
            if other_digest == digest:
                raise ValueError("Another memory with the same normalized content already exists")
        if title is not None and (not isinstance(title, str) or not title.strip() or len(title) > 200):
            raise ValueError("title must contain 1 to 200 characters")
        body = json.dumps({"owner_id": owner, "content": clean, "metadata": safe_metadata,
                           "content_hash": digest}, ensure_ascii=False, allow_nan=False)
        updated = store.update_note(int(memory_id), required_tags=[_TAG, f"owner:{owner}"],
                                    title=(title or note["title"]).strip(), body=body,
                                    created_at=datetime.now(timezone.utc).isoformat())
        if updated is None:
            return None
        _remove_memory_vector(int(memory_id), previous)
        return {**updated, "content": clean, "metadata": safe_metadata}
    return None


def delete_memory(memory_id: int, *, owner_id: str) -> bool:
    owner = _owner(owner_id)
    note = next((item for item in _notes(owner) if int(item["id"]) == int(memory_id)), None)
    if note is None:
        return False
    try:
        payload = json.loads(note["body"])
    except (ValueError, TypeError):
        payload = {"owner_id": owner}
    removed = bool(store.delete_note(int(memory_id), required_tags=[_TAG, f"owner:{owner}"]))
    if removed:
        _remove_memory_vector(int(memory_id), payload)
    return removed


def apply_retention(*, owner_id: str, retention_days: int,
                    now: datetime | None = None) -> int:
    owner = _owner(owner_id)
    if isinstance(retention_days, bool) or not isinstance(retention_days, int) or not 1 <= retention_days <= 36500:
        raise ValueError("retention_days must be between 1 and 36500")
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=retention_days)).isoformat()
    removed = 0
    for note in _notes(owner):
        if note.get("created_at", "") < cutoff:
            try:
                payload = json.loads(note["body"])
            except (ValueError, TypeError):
                payload = {"owner_id": owner}
            deleted = store.delete_note(int(note["id"]), required_tags=[_TAG, f"owner:{owner}"])
            if deleted:
                removed += 1
                _remove_memory_vector(int(note["id"]), payload)
    return removed


def recall(query: str, *, owner_id: str, limit: int = 10) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        raise ValueError("query must contain 1 to 1000 characters")
    bounded = max(1, min(int(limit), 50))
    terms = set(_tokens(query))
    if not terms:
        return []
    candidates = []
    for note in _notes(owner):
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        content = payload.get("content", "")
        counts = Counter(_tokens(note.get("title", "") + " " + content))
        matched = {word: counts[word] for word in terms if counts[word]}
        if not matched:
            continue
        length_norm = 0.5 + 0.5 * min(3.0, sum(counts.values()) / 120.0)
        score = sum(1.0 + math.log1p(count) for count in matched.values()) / length_norm
        candidates.append({"memory_id": note["id"], "title": note["title"], "content": content,
            "metadata": payload.get("metadata", {}), "created_at": note["created_at"],
            "score": round(score, 4), "source": "workspace_research_notes"})
    return sorted(candidates, key=lambda item: (item["score"], item["created_at"]),
                  reverse=True)[:bounded]


def recall_hybrid(query: str, *, owner_id: str, limit: int = 10,
                  query_vector: list[float] | None = None,
                  embedding_provider: str | None = None,
                  embedding_model: str | None = None) -> list[dict[str, Any]]:
    """Fuse lexical recall and optional ANN/cosine results using reciprocal-rank fusion."""
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 50))
    lexical = recall(query, owner_id=owner, limit=min(50, bounded * 3))
    semantic: list[dict[str, Any]] = []
    if query_vector is not None:
        from nexora.knowledge.vector import search
        semantic = search(query_vector, owner_id=owner, index_name="memory",
                          limit=min(50, bounded * 3),
                          embedding_provider=embedding_provider,
                          embedding_model=embedding_model)
    fused: dict[str, dict[str, Any]] = {}
    for rank, item in enumerate(lexical, 1):
        key = str(item["memory_id"])
        fused[key] = {**item, "lexical_rank": rank, "semantic_rank": None,
                      "score": 1.0 / (60 + rank)}
    for rank, item in enumerate(semantic, 1):
        memory_id = item.get("metadata", {}).get("memory_id")
        if memory_id is None:
            continue
        key = str(memory_id)
        if key not in fused:
            fused[key] = {"memory_id": memory_id, "title": "Memory",
                          "content": item.get("content", ""), "metadata": item.get("metadata", {}),
                          "created_at": item.get("created_at", ""), "lexical_rank": None,
                          "semantic_rank": rank, "score": 0.0, "source": "vector_memory"}
        else:
            fused[key]["semantic_rank"] = rank
        fused[key]["score"] += 1.0 / (60 + rank)
    active_ids = {str(item["note"]["id"]) for item in _notes(owner)}
    fused = {key: value for key, value in fused.items() if key in active_ids}
    return sorted(fused.values(), key=lambda item: (item["score"], item["created_at"]),
                  reverse=True)[:bounded]


def list_memories(*, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 100))
    result = []
    for note in _notes(owner):
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        result.append({"memory_id": note["id"], "title": note["title"],
                       "content": payload.get("content", ""),
                       "metadata": payload.get("metadata", {}),
                       "created_at": note["created_at"]})
        if len(result) >= bounded:
            break
    return result
