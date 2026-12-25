"""Owner-scoped cosine vector retrieval with pluggable external embeddings.

This module stores caller-supplied vectors. It does not pretend to generate
embeddings: connect an embedding model separately and pass its vectors here.
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from typing import Any

from nexora.storage.sqlite import store

_TAG = "nexora-vector-document"
_MAX_DIMENSIONS = 4096
_MAX_DOCUMENTS_SCANNED = 50000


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


def _owner_notes(owner: str):
    """Stream only this owner's vector notes in bounded keyset-paginated batches."""
    required = [_TAG, f"owner:{owner}"]
    if not hasattr(store, "list_notes_by_tags"):
        yield from (note for note in store.list_notes()
                    if set(required).issubset(set(note.get("tags", []))))
        return
    before_id = None
    while True:
        batch = store.list_notes_by_tags(required, limit=1000, before_id=before_id)
        if not batch:
            break
        yield from batch
        before_id = min(int(item["id"]) for item in batch)
        if len(batch) < 1000:
            break


def _vector(value: list[float], *, expected_dimensions: int | None = None) -> list[float]:
    if not isinstance(value, list) or not 1 <= len(value) <= _MAX_DIMENSIONS:
        raise ValueError("vector must contain 1 to 4096 numeric dimensions")
    if expected_dimensions is not None and len(value) != expected_dimensions:
        raise ValueError("query vector dimensions do not match indexed documents")
    result = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError("vector values must be finite numbers")
        result.append(float(item))
    if math.sqrt(sum(item * item for item in result)) == 0.0:
        raise ValueError("zero vectors cannot be indexed or searched")
    return result


def add_document(document_id: str, content: str, vector: list[float], *,
                 owner_id: str, index_name: str = "default",
                 metadata: dict[str, Any] | None = None,
                 embedding_provider: str | None = None,
                 embedding_model: str | None = None) -> dict[str, Any]:
    owner = _owner(owner_id)
    backend = os.getenv("NEXORA_VECTOR_BACKEND", "sqlite").strip().lower()
    if backend not in {"sqlite", "qdrant"}:
        raise ValueError("NEXORA_VECTOR_BACKEND must be sqlite or qdrant")
    if not isinstance(document_id, str) or not document_id.strip() or len(document_id) > 160:
        raise ValueError("document_id must contain 1 to 160 characters")
    if not isinstance(index_name, str) or not index_name.strip() or len(index_name) > 80:
        raise ValueError("index_name must contain 1 to 80 characters")
    if not isinstance(content, str) or not content.strip() or len(content) > 20000:
        raise ValueError("content must contain 1 to 20000 characters")
    metadata = metadata or {}
    if not isinstance(metadata, dict) or len(metadata) > 30:
        raise ValueError("metadata must be an object with at most 30 keys")
    metadata = _safe_metadata(metadata)
    encoded_metadata = json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    if len(encoded_metadata.encode("utf-8")) > 8192:
        raise ValueError("metadata must not exceed 8 KiB")
    values = _vector(vector)
    if backend == "qdrant":
        from nexora.knowledge.qdrant import QdrantVectorStore
        return QdrantVectorStore().add_document(
            owner_id=owner, index_name=index_name.strip(), document_id=document_id.strip(),
            content=content.strip(), vector=values, metadata=metadata,
            embedding_provider=embedding_provider, embedding_model=embedding_model,
        )
    for note in _owner_notes(owner):
        if _TAG not in note.get("tags", []) or f"owner:{owner}" not in note.get("tags", []):
            continue
        try:
            old = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        if old.get("index_name", "default") != index_name.strip():
            continue
        if old.get("document_id") == document_id:
            raise ValueError("document_id already exists in this index; vector documents are immutable")
        if len(old.get("vector", [])) != len(values):
            raise ValueError("all vectors in one owner index must use the same dimensions")
    record = {
        "document_id": document_id.strip(), "index_name": index_name.strip(),
        "content": content.strip(), "vector": values, "dimensions": len(values), "metadata": metadata,
        "embedding_provider": embedding_provider, "embedding_model": embedding_model,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    store.create_note(
        "Vector document: " + record["document_id"],
        json.dumps(record, ensure_ascii=False, allow_nan=False),
        [_TAG, f"owner:{owner}"], record["created_at"],
    )
    return {key: value for key, value in record.items() if key != "vector"} | {
        "storage": "sqlite_exact_cosine"
    }


def search(query_vector: list[float], *, owner_id: str, index_name: str = "default",
           limit: int = 10, embedding_provider: str | None = None,
           embedding_model: str | None = None) -> list[dict[str, Any]]:
    owner = _owner(owner_id)
    if not isinstance(index_name, str) or not index_name.strip() or len(index_name) > 80:
        raise ValueError("index_name must contain 1 to 80 characters")
    bounded = max(1, min(int(limit), 50))
    backend = os.getenv("NEXORA_VECTOR_BACKEND", "sqlite").strip().lower()
    if backend not in {"sqlite", "qdrant"}:
        raise ValueError("NEXORA_VECTOR_BACKEND must be sqlite or qdrant")
    query = _vector(query_vector)
    if backend == "qdrant":
        from nexora.knowledge.qdrant import QdrantVectorStore
        return QdrantVectorStore().search(
            owner_id=owner, index_name=index_name.strip(), vector=query,
            limit=bounded, embedding_provider=embedding_provider,
            embedding_model=embedding_model,
        )

    candidates = []
    dimensions = None
    for note in _owner_notes(owner):
        tags = note.get("tags", [])
        if _TAG not in tags or f"owner:{owner}" not in tags:
            continue
        try:
            record = json.loads(note["body"])
            if record.get("index_name", "default") != index_name.strip():
                continue
            if embedding_provider is not None and record.get("embedding_provider") != embedding_provider:
                continue
            if embedding_model is not None and record.get("embedding_model") != embedding_model:
                continue
            stored_vector = _vector(record.get("vector", []))
        except (ValueError, TypeError, KeyError):
            continue
        if dimensions is None:
            dimensions = len(stored_vector)
        if len(stored_vector) != dimensions:
            continue
        candidates.append((record, stored_vector))
        if len(candidates) >= _MAX_DOCUMENTS_SCANNED:
            break
    if not candidates:
        return []
    query = _vector(query_vector, expected_dimensions=dimensions)
    query_norm = math.sqrt(sum(item * item for item in query))
    results = []
    for record, stored_vector in candidates:
        norm = math.sqrt(sum(item * item for item in stored_vector))
        score = sum(a * b for a, b in zip(query, stored_vector)) / (query_norm * norm)
        results.append({
            "document_id": record["document_id"], "index_name": record.get("index_name", "default"),
            "content": record["content"],
            "metadata": record.get("metadata", {}), "created_at": record["created_at"],
            "score": round(max(-1.0, min(1.0, score)), 8),
        })
    results.sort(key=lambda item: (item["score"], item["created_at"]), reverse=True)
    return results[:bounded]

def index_info(*, owner_id: str, index_name: str = "default",
               dimensions: int | None = None,
               embedding_provider: str | None = None,
               embedding_model: str | None = None) -> dict[str, Any]:
    owner = _owner(owner_id)
    if not isinstance(index_name, str) or not index_name.strip() or len(index_name) > 80:
        raise ValueError("index_name must contain 1 to 80 characters")
    index_name = index_name.strip()
    backend = os.getenv("NEXORA_VECTOR_BACKEND", "sqlite").strip().lower()
    if backend not in {"sqlite", "qdrant"}:
        raise ValueError("NEXORA_VECTOR_BACKEND must be sqlite or qdrant")
    if backend == "qdrant":
        if dimensions is None or not 1 <= dimensions <= 4096:
            raise ValueError("dimensions are required for Qdrant index inspection")
        from nexora.knowledge.qdrant import QdrantVectorStore
        return QdrantVectorStore().index_info(
            owner_id=owner, index_name=index_name,
            dimensions=dimensions, embedding_provider=embedding_provider,
            embedding_model=embedding_model,
        )
    dimensions: set[int] = set()
    embedding_models: set[tuple[str, str]] = set()
    count = 0
    has_unlabelled = False
    for note in _owner_notes(owner):
        tags = note.get("tags", [])
        if _TAG not in tags or f"owner:{owner}" not in tags:
            continue
        try:
            record = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        if record.get("index_name", "default") != index_name.strip():
            continue
        count += 1
        dimensions.add(int(record.get("dimensions", len(record.get("vector", [])))))
        provider = record.get("embedding_provider")
        model = record.get("embedding_model")
        if provider and model:
            embedding_models.add((str(provider), str(model)))
        else:
            has_unlabelled = True
    return {
        "backend": "sqlite", "index_name": index_name.strip(), "document_count": count,
        "dimensions": sorted(dimensions),
        "embedding_models": [{"provider": p, "model": m} for p, m in sorted(embedding_models)],
        "has_unlabelled_vectors": has_unlabelled,
    }


def delete_document(document_id: str, *, owner_id: str, index_name: str = "default",
                    embedding_provider: str | None = None,
                    embedding_model: str | None = None) -> bool:
    """Delete one vector document without crossing owner/index/model boundaries."""
    owner = _owner(owner_id)
    if not isinstance(document_id, str) or not document_id.strip() or len(document_id) > 160:
        raise ValueError("document_id must contain 1 to 160 characters")
    if not isinstance(index_name, str) or not index_name.strip() or len(index_name) > 80:
        raise ValueError("index_name must contain 1 to 80 characters")
    backend = os.getenv("NEXORA_VECTOR_BACKEND", "sqlite").strip().lower()
    if backend == "qdrant":
        from nexora.knowledge.qdrant import QdrantVectorStore
        return QdrantVectorStore().delete_document(
            owner_id=owner, index_name=index_name.strip(), document_id=document_id.strip(),
            embedding_provider=embedding_provider, embedding_model=embedding_model)
    if backend != "sqlite":
        raise ValueError("NEXORA_VECTOR_BACKEND must be sqlite or qdrant")
    notes = _owner_notes(owner)
    removed = False
    for note in notes:
        try:
            record = json.loads(note["body"])
        except (ValueError, TypeError, KeyError):
            continue
        if (record.get("document_id") == document_id.strip()
                and record.get("index_name", "default") == index_name.strip()
                and (embedding_provider is None or record.get("embedding_provider") == embedding_provider)
                and (embedding_model is None or record.get("embedding_model") == embedding_model)):
            removed = bool(store.delete_note(int(note["id"]),
                required_tags=[_TAG, f"owner:{owner}"])) or removed
    return removed
