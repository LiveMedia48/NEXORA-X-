"""Append-only, owner-scoped knowledge graph on the existing research-note store."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from nexora.storage.sqlite import store

_ENTITY_TAG = "nexora-graph-entity"
_RELATION_TAG = "nexora-graph-relation"
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,119}$")


def _owner(owner_id: str) -> str:
    if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
        raise ValueError("owner_id must contain 1 to 160 characters")
    return owner_id.strip()


def _safe_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    forbidden = ("password", "secret", "token", "api_key", "credential", "private_key")
    def inspect(value: Any) -> bool:
        if isinstance(value, dict):
            return any(any(term in str(key).casefold() for term in forbidden) or inspect(item)
                       for key, item in value.items())
        if isinstance(value, list):
            return any(inspect(item) for item in value)
        return False
    if inspect(metadata):
        raise ValueError("metadata must not contain credentials or secret values")
    return metadata


def _notes(owner_id: str, tag: str) -> list[dict[str, Any]]:
    result = []
    required = [tag, f"owner:{owner_id}"]
    if hasattr(store, "list_notes_by_tags"):
        notes = []
        before_id = None
        while True:
            batch = store.list_notes_by_tags(required, limit=1000, before_id=before_id)
            if not batch:
                break
            notes.extend(batch)
            before_id = min(int(item["id"]) for item in batch)
            if len(batch) < 1000:
                break
    else:
        notes = store.list_notes()
    for note in notes:
        tags = note.get("tags", [])
        if not set(required).issubset(set(tags)):
            continue
        try:
            payload = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        result.append({"note": note, "payload": payload})
    return result


def create_entity(name: str, entity_type: str, *, owner_id: str,
                  description: str = "", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    owner = _owner(owner_id)
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError("name must contain 1 to 200 characters")
    if not isinstance(entity_type, str) or not entity_type.strip() or len(entity_type) > 80:
        raise ValueError("entity_type must contain 1 to 80 characters")
    if not isinstance(description, str) or len(description) > 4000:
        raise ValueError("description must not exceed 4000 characters")
    metadata = metadata or {}
    if not isinstance(metadata, dict) or len(metadata) > 30:
        raise ValueError("metadata must be an object with at most 30 keys")
    metadata = _safe_metadata(metadata)
    encoded = json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > 8192:
        raise ValueError("metadata must not exceed 8 KiB")
    entity = {
        "entity_id": str(uuid4()), "name": name.strip(),
        "entity_type": entity_type.strip().casefold(),
        "description": description.strip(), "metadata": metadata,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    store.create_note(
        "Graph entity: " + entity["name"], json.dumps(entity, ensure_ascii=False, allow_nan=False),
        [_ENTITY_TAG, f"owner:{owner}"], entity["created_at"],
    )
    return entity


def list_entities(*, owner_id: str, limit: int = 100) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 500))
    items = [item["payload"] for item in _notes(owner, _ENTITY_TAG)]
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return items[:bounded]


def create_relation(subject_id: str, predicate: str, object_id: str, *, owner_id: str,
                    confidence: float = 1.0, evidence: list[str] | None = None) -> dict[str, Any]:
    owner = _owner(owner_id)
    if not _SAFE_ID.fullmatch(subject_id or "") or not _SAFE_ID.fullmatch(object_id or ""):
        raise ValueError("subject_id and object_id must be valid entity IDs")
    if subject_id == object_id:
        raise ValueError("self-relations are not allowed")
    if not isinstance(predicate, str) or not predicate.strip() or len(predicate) > 120:
        raise ValueError("predicate must contain 1 to 120 characters")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence must be between 0 and 1")
    evidence = evidence or []
    if not isinstance(evidence, list) or len(evidence) > 20 or any(
        not isinstance(item, str) or not item.strip() or len(item) > 1000 for item in evidence
    ):
        raise ValueError("evidence must contain at most 20 non-empty strings of at most 1000 characters")
    entity_ids = {item["payload"].get("entity_id") for item in _notes(owner, _ENTITY_TAG)}
    if subject_id not in entity_ids or object_id not in entity_ids:
        raise KeyError("Both relation endpoints must exist in the current user's graph")
    relation = {
        "relation_id": str(uuid4()), "subject_id": subject_id,
        "predicate": predicate.strip().casefold(), "object_id": object_id,
        "confidence": float(confidence), "evidence": evidence,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    store.create_note(
        "Graph relation: " + relation["predicate"],
        json.dumps(relation, ensure_ascii=False, allow_nan=False),
        [_RELATION_TAG, f"owner:{owner}"], relation["created_at"],
    )
    return relation


def list_relations(*, owner_id: str, entity_id: str | None = None,
                   limit: int = 200) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    bounded = max(1, min(int(limit), 1000))
    items = [item["payload"] for item in _notes(owner, _RELATION_TAG)]
    if entity_id:
        items = [item for item in items
                 if item.get("subject_id") == entity_id or item.get("object_id") == entity_id]
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return items[:bounded]


def get_subgraph(entity_id: str, *, owner_id: str, limit: int = 100) -> dict[str, Any] | None:
    owner = _owner(owner_id)
    entities = {item["payload"]["entity_id"]: item["payload"]
                for item in _notes(owner, _ENTITY_TAG)}
    entity = entities.get(entity_id)
    if entity is None:
        return None
    relations = list_relations(owner_id=owner, entity_id=entity_id, limit=limit)
    related_ids = {entity_id}
    for relation in relations:
        related_ids.add(relation["subject_id"])
        related_ids.add(relation["object_id"])
    return {
        "root": entity,
        "entities": [entities[item] for item in related_ids if item in entities],
        "relations": relations,
        "storage": "append_only_research_notes",
        "limitations": ["Graph traversal is one hop; no graph database or recursive query planner is configured."],
    }


def update_entity(entity_id: str, *, owner_id: str, name: str | None = None,
                  entity_type: str | None = None, description: str | None = None,
                  metadata: dict[str, Any] | None = None) -> dict[str, Any] | None:
    owner = _owner(owner_id)
    for item in _notes(owner, _ENTITY_TAG):
        entity = item["payload"]
        if entity.get("entity_id") != entity_id:
            continue
        if name is not None:
            if not isinstance(name, str) or not name.strip() or len(name) > 200:
                raise ValueError("name must contain 1 to 200 characters")
            entity["name"] = name.strip()
        if entity_type is not None:
            if not isinstance(entity_type, str) or not entity_type.strip() or len(entity_type) > 80:
                raise ValueError("entity_type must contain 1 to 80 characters")
            entity["entity_type"] = entity_type.strip().casefold()
        if description is not None:
            if not isinstance(description, str) or len(description) > 4000:
                raise ValueError("description must not exceed 4000 characters")
            entity["description"] = description.strip()
        if metadata is not None:
            if not isinstance(metadata, dict) or len(metadata) > 30:
                raise ValueError("metadata must be an object with at most 30 keys")
            safe = _safe_metadata(metadata)
            if len(json.dumps(safe, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 8192:
                raise ValueError("metadata must not exceed 8 KiB")
            entity["metadata"] = safe
        entity["updated_at"] = datetime.now(timezone.utc).isoformat()
        updated = store.update_note(item["note"]["id"],
            required_tags=[_ENTITY_TAG, f"owner:{owner}"],
            title="Graph entity: " + entity["name"],
            body=json.dumps(entity, ensure_ascii=False, allow_nan=False),
            created_at=entity["updated_at"])
        return entity if updated else None
    return None


def delete_entity(entity_id: str, *, owner_id: str) -> bool:
    owner = _owner(owner_id)
    target = next((item for item in _notes(owner, _ENTITY_TAG)
                   if item["payload"].get("entity_id") == entity_id), None)
    if target is None:
        return False
    # Remove incident edges first; every deletion is constrained by the owner's graph tags.
    for relation in _notes(owner, _RELATION_TAG):
        payload = relation["payload"]
        if payload.get("subject_id") == entity_id or payload.get("object_id") == entity_id:
            store.delete_note(relation["note"]["id"],
                              required_tags=[_RELATION_TAG, f"owner:{owner}"])
    return bool(store.delete_note(target["note"]["id"],
                                  required_tags=[_ENTITY_TAG, f"owner:{owner}"]))


def update_relation(relation_id: str, *, owner_id: str,
                    predicate: str | None = None, confidence: float | None = None,
                    evidence: list[str] | None = None) -> dict[str, Any] | None:
    owner = _owner(owner_id)
    for item in _notes(owner, _RELATION_TAG):
        relation = item["payload"]
        if relation.get("relation_id") != relation_id:
            continue
        if predicate is not None:
            if not isinstance(predicate, str) or not predicate.strip() or len(predicate) > 120:
                raise ValueError("predicate must contain 1 to 120 characters")
            relation["predicate"] = predicate.strip().casefold()
        if confidence is not None:
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                raise ValueError("confidence must be between 0 and 1")
            relation["confidence"] = float(confidence)
        if evidence is not None:
            if not isinstance(evidence, list) or len(evidence) > 20 or any(
                not isinstance(value, str) or not value.strip() or len(value) > 1000
                for value in evidence
            ):
                raise ValueError("evidence must contain at most 20 non-empty strings of at most 1000 characters")
            relation["evidence"] = evidence
        relation["updated_at"] = datetime.now(timezone.utc).isoformat()
        updated = store.update_note(item["note"]["id"],
            required_tags=[_RELATION_TAG, f"owner:{owner}"],
            title="Graph relation: " + relation["predicate"],
            body=json.dumps(relation, ensure_ascii=False, allow_nan=False),
            created_at=relation["updated_at"])
        return relation if updated else None
    return None


def delete_relation(relation_id: str, *, owner_id: str) -> bool:
    owner = _owner(owner_id)
    for item in _notes(owner, _RELATION_TAG):
        if item["payload"].get("relation_id") == relation_id:
            return bool(store.delete_note(item["note"]["id"],
                required_tags=[_RELATION_TAG, f"owner:{owner}"]))
    return False
