"""Deterministic contract tests for the optional Qdrant vector adapter."""
import pytest

from nexora.knowledge.qdrant import QdrantHTTPError, QdrantVectorStore


def _store():
    instance = QdrantVectorStore.__new__(QdrantVectorStore)
    instance.base_url = "https://qdrant.example"
    instance.api_key = "test-key"
    instance.prefix = "nexora"
    return instance


def test_collection_names_partition_index_dimensions_and_embedding_model():
    store = _store()
    first = store.collection_name("default", 3, "openai", "text-embedding-3-small")
    assert first == store.collection_name("default", 3, "openai", "text-embedding-3-small")
    assert first != store.collection_name("default", 3, "gemini", "gemini-embedding-001")
    assert first != store.collection_name("other", 3, "openai", "text-embedding-3-small")
    assert first != store.collection_name("default", 4, "openai", "text-embedding-3-small")


def test_qdrant_add_creates_collection_and_persists_owner_scoped_payload(monkeypatch):
    store = _store()
    calls = []

    def request(method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET":
            raise QdrantHTTPError(404)
        if method == "POST" and path.endswith("/points"):
            return {"result": []}
        return {"result": {"status": "ok"}}

    monkeypatch.setattr(store, "_request", request)
    result = store.add_document(
        owner_id="user-1", index_name="default", document_id="doc-1",
        content="source text", vector=[0.1, 0.2, 0.3], metadata={"topic": "ai"},
        embedding_provider="openai", embedding_model="text-embedding-3-small",
    )
    assert result["storage"] == "qdrant"
    assert result["document_id"] == "doc-1"
    assert calls[0][0] == "GET"
    assert calls[1][0] == "PUT"
    point_write = calls[-1]
    assert point_write[0] == "PUT"
    payload = point_write[2]["points"][0]["payload"]
    assert payload["owner_id"] == "user-1"
    assert payload["index_name"] == "default"
    assert payload["embedding_model"] == "text-embedding-3-small"


def test_qdrant_add_rejects_duplicate_document_id(monkeypatch):
    store = _store()
    def request(method, path, payload=None):
        if method == "GET":
            return {"result": {"status": "ok"}}
        if method == "POST":
            return {"result": [{"id": "existing"}]}
        raise AssertionError("duplicate document must not be overwritten")
    monkeypatch.setattr(store, "_request", request)
    with pytest.raises(ValueError, match="already exists"):
        store.add_document(
            owner_id="user-1", index_name="default", document_id="doc-1",
            content="source text", vector=[0.1, 0.2], metadata={},
            embedding_provider=None, embedding_model=None,
        )


def test_qdrant_search_always_filters_owner_and_index(monkeypatch):
    store = _store()
    captured = {}
    def request(method, path, payload=None):
        if method == "GET":
            return {"result": {"status": "ok"}}
        captured.update(payload)
        return {"result": [{
            "score": 0.9,
            "payload": {"document_id": "doc-1", "index_name": "default",
                        "content": "evidence", "metadata": {}, "created_at": "2026-01-01"},
        }]}
    monkeypatch.setattr(store, "_request", request)
    results = store.search(owner_id="user-1", index_name="default",
                           vector=[0.1, 0.2], limit=5)
    assert results[0]["document_id"] == "doc-1"
    must = captured["filter"]["must"]
    assert {"key": "owner_id", "match": {"value": "user-1"}} in must
    assert {"key": "index_name", "match": {"value": "default"}} in must


def test_qdrant_endpoint_requires_secure_origin(monkeypatch):
    monkeypatch.setenv("NEXORA_QDRANT_URL", "http://remote.example")
    with pytest.raises(ValueError, match="loopback"):
        QdrantVectorStore()

def test_qdrant_delete_uses_owner_index_and_document_filters(monkeypatch):
    store = _store()
    captured = []

    def request(method, path, payload=None):
        captured.append((method, path, payload))
        if method == "GET":
            return {"result": {"collections": [{"name": "nexora_abc"}]}}
        if path.endswith("/points/count"):
            return {"result": {"count": 1}}
        return {"result": {"status": "ok"}}

    monkeypatch.setattr(store, "_request", request)
    assert store.delete_document(owner_id="alice", index_name="memory",
        document_id="memory-7", embedding_provider="openai",
        embedding_model="text-embedding-3-small")
    delete_call = captured[-1]
    assert delete_call[0] == "POST"
    assert delete_call[1].endswith("/points/delete?wait=true")
    must = delete_call[2]["filter"]["must"]
    assert {"key": "owner_id", "match": {"value": "alice"}} in must
    assert {"key": "index_name", "match": {"value": "memory"}} in must
    assert {"key": "document_id", "match": {"value": "memory-7"}} in must
