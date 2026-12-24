"""Deterministic tests for bounded public research discovery adapters."""
import json

import pytest

from nexora.research import connectors


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body
    def __enter__(self):
        return self
    def __exit__(self, *_args):
        return False
    def read(self, amount=-1):
        return self.body if amount < 0 else self.body[:amount]


class FakeOpener:
    def __init__(self, body: bytes):
        self.body = body
        self.request = None
        self.timeout = None
    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        return FakeResponse(self.body)


def test_crossref_search_normalizes_publication_and_abstract(monkeypatch):
    payload = {"message": {"items": [{
        "DOI": "10.1234/example.1",
        "title": ["A Test Publication"],
        "publisher": "Example Press",
        "type": "journal-article",
        "author": [{"given": "Ada", "family": "Lovelace"}],
        "published": {"date-parts": [[2025, 3, 4]]},
        "abstract": "<jats:p>Useful <jats:italic>research</jats:italic> abstract.</jats:p>",
    }]}}
    opener = FakeOpener(json.dumps(payload).encode())
    monkeypatch.setattr(connectors, "build_opener", lambda *args, **kwargs: opener)
    result = connectors.search_publications("crossref", "multimodal robotics", 5)
    assert result["count"] == 1
    item = result["items"][0]
    assert item["external_id"] == "10.1234/example.1"
    assert item["url"] == "https://doi.org/10.1234/example.1"
    assert item["authors"] == ["Ada Lovelace"]
    assert item["published_at"] == "2025-03-04"
    assert item["evidence_text"] == "Useful research abstract."
    assert opener.request.full_url.startswith("https://api.crossref.org/works?")
    assert opener.timeout == 20


def test_arxiv_search_parses_atom_metadata(monkeypatch):
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>https://arxiv.org/abs/2401.12345v2</id>
        <title>  A Quantum Paper  </title>
        <summary> An abstract about quantum systems. </summary>
        <published>2024-01-20T00:00:00Z</published>
        <author><name>Ada Lovelace</name></author>
      </entry>
    </feed>"""
    opener = FakeOpener(xml)
    monkeypatch.setattr(connectors, "build_opener", lambda *args, **kwargs: opener)
    result = connectors.search_publications("arxiv", "quantum systems", 3)
    assert result["count"] == 1
    item = result["items"][0]
    assert item["external_id"] == "2401.12345v2"
    assert item["url"] == "https://arxiv.org/abs/2401.12345"
    assert item["evidence_text"] == "An abstract about quantum systems."
    assert item["provenance"] == "arxiv_api"
    assert "export.arxiv.org/api/query?" in opener.request.full_url


def test_research_discovery_rejects_unsafe_queries_and_limits():
    with pytest.raises(ValueError):
        connectors.search_publications("unknown", "quantum systems", 5)
    with pytest.raises(ValueError):
        connectors.search_publications("arxiv", "x", 5)
    with pytest.raises(ValueError):
        connectors.search_publications("crossref", "quantum systems", 11)


def test_arxiv_discovery_rejects_dtd_entities(monkeypatch):
    opener = FakeOpener(b"<!DOCTYPE feed [<!ENTITY x 'boom'>]><feed/>")
    monkeypatch.setattr(connectors, "build_opener", lambda *args, **kwargs: opener)
    with pytest.raises(RuntimeError, match="DTD"):
        connectors.search_publications("arxiv", "quantum systems", 1)
