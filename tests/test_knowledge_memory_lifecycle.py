"""Lifecycle, isolation and retrieval regression tests for long-term memory."""
from datetime import datetime, timedelta, timezone

import pytest

from nexora.knowledge import memory
from nexora.storage.sqlite import SQLiteStore


@pytest.fixture
def isolated_store(tmp_path, monkeypatch):
    instance = SQLiteStore(str(tmp_path / "knowledge.db"))
    monkeypatch.setattr(memory, "store", instance)
    return instance


def test_memory_deduplicates_normalized_content_per_owner(isolated_store):
    first = memory.remember("  NEXORA   memory graph ", owner_id="alice")
    duplicate = memory.remember("nexora memory graph", owner_id="alice")
    other_owner = memory.remember("nexora memory graph", owner_id="bob")
    assert first["id"] == duplicate["id"]
    assert duplicate["deduplicated"] is True
    assert other_owner["id"] != first["id"]


def test_update_and_delete_are_owner_scoped(isolated_store):
    item = memory.remember("initial content", owner_id="alice")
    assert memory.update_memory(item["id"], "updated content", owner_id="bob") is None
    updated = memory.update_memory(item["id"], "updated content", owner_id="alice")
    assert updated["content"] == "updated content"
    assert memory.delete_memory(item["id"], owner_id="bob") is False
    assert memory.delete_memory(item["id"], owner_id="alice") is True
    assert memory.list_memories(owner_id="alice") == []


def test_retention_deletes_only_expired_owner_memories(isolated_store):
    old = memory.remember("old item", owner_id="alice")
    recent = memory.remember("recent item", owner_id="alice")
    foreign = memory.remember("foreign item", owner_id="bob")
    old_time = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    isolated_store.update_note(old["id"], required_tags=["nexora-memory", "owner:alice"],
        title="Memory", body=old["body"], created_at=old_time)
    removed = memory.apply_retention(owner_id="alice", retention_days=30)
    assert removed == 1
    remaining = {item["memory_id"] for item in memory.list_memories(owner_id="alice")}
    assert recent["id"] in remaining
    assert foreign["id"] in {item["memory_id"] for item in memory.list_memories(owner_id="bob")}


def test_tagged_note_query_uses_all_required_tags(isolated_store):
    isolated_store.create_note("A", "one", ["nexora-memory", "owner:alice"], "2026-01-01")
    isolated_store.create_note("B", "two", ["nexora-memory", "owner:bob"], "2026-01-01")
    rows = isolated_store.list_notes_by_tags(["nexora-memory", "owner:alice"], limit=10)
    assert len(rows) == 1
    assert rows[0]["title"] == "A"


def test_hybrid_recall_works_without_vector_backend(isolated_store):
    memory.remember("Qdrant vector retrieval architecture", owner_id="alice")
    result = memory.recall_hybrid("vector retrieval", owner_id="alice")
    assert result
    assert result[0]["content"] == "Qdrant vector retrieval architecture"
    assert result[0]["lexical_rank"] == 1


def test_graph_entities_and_relations_are_owner_scoped_and_cascaded(monkeypatch, tmp_path):
    from nexora.knowledge import graph
    isolated = SQLiteStore(str(tmp_path / "graph.db"))
    monkeypatch.setattr(graph, "store", isolated)
    left = graph.create_entity("NEXORA", "project", owner_id="alice")
    right = graph.create_entity("Vector Store", "component", owner_id="alice")
    foreign = graph.create_entity("Private", "project", owner_id="bob")
    relation = graph.create_relation(left["entity_id"], "uses", right["entity_id"],
                                     owner_id="alice", confidence=0.9)
    assert graph.update_relation(relation["relation_id"], owner_id="bob",
                                 predicate="owns") is None
    changed = graph.update_relation(relation["relation_id"], owner_id="alice",
                                    confidence=0.7)
    assert changed["confidence"] == 0.7
    assert graph.delete_entity(left["entity_id"], owner_id="bob") is False
    assert graph.delete_entity(left["entity_id"], owner_id="alice") is True
    assert graph.list_relations(owner_id="alice") == []
    assert graph.get_subgraph(foreign["entity_id"], owner_id="alice") is None


def test_memory_delete_removes_sqlite_semantic_vector(monkeypatch, tmp_path):
    from nexora.knowledge import vector
    isolated = SQLiteStore(str(tmp_path / "memory-vector.db"))
    monkeypatch.setattr(memory, "store", isolated)
    monkeypatch.setattr(vector, "store", isolated)
    item = memory.remember("semantic vector cleanup", owner_id="alice",
                           vector=[0.1, 0.2, 0.3])
    before = vector.search([0.1, 0.2, 0.3], owner_id="alice", index_name="memory")
    assert before and before[0]["metadata"]["memory_id"] == item["id"]
    assert memory.delete_memory(item["id"], owner_id="alice")
    after = vector.search([0.1, 0.2, 0.3], owner_id="alice", index_name="memory")
    assert after == []


def test_vector_delete_cannot_cross_owner_or_index(monkeypatch, tmp_path):
    from nexora.knowledge import vector
    isolated = SQLiteStore(str(tmp_path / "vector-delete.db"))
    monkeypatch.setattr(vector, "store", isolated)
    vector.add_document("doc-1", "private text", [0.1, 0.2], owner_id="alice")
    assert vector.delete_document("doc-1", owner_id="bob") is False
    assert vector.delete_document("doc-1", owner_id="alice", index_name="other") is False
    assert vector.delete_document("doc-1", owner_id="alice") is True


def test_sqlite_vector_search_respects_embedding_identity(monkeypatch, tmp_path):
    from nexora.knowledge import vector
    isolated = SQLiteStore(str(tmp_path / "embedding-partitions.db"))
    monkeypatch.setattr(vector, "store", isolated)
    vector.add_document("openai-doc", "openai content", [1.0, 0.0],
        owner_id="alice", index_name="shared", embedding_provider="openai",
        embedding_model="text-embedding-3-small")
    vector.add_document("gemini-doc", "gemini content", [0.0, 1.0],
        owner_id="alice", index_name="shared", embedding_provider="gemini",
        embedding_model="gemini-embedding-001")
    results = vector.search([1.0, 0.0], owner_id="alice", index_name="shared",
        embedding_provider="openai", embedding_model="text-embedding-3-small")
    assert [item["document_id"] for item in results] == ["openai-doc"]
