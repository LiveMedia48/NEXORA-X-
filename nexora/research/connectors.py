"""Bounded publication discovery using fixed Crossref and arXiv public APIs.

Only fixed HTTPS origins are contacted. User query text is encoded as data and
never used as a URL or hostname. Search results are suggestions until imported
by an authenticated user into the workspace evidence registry.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
from typing import Any

_MAX_RESPONSE = 2 * 1024 * 1024
_QUERY = re.compile(r"[^\w\s.,:;()\[\]/+\-]", re.UNICODE)
_ARXIV_ID = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?$", re.I)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        clean = " ".join(data.split())
        if clean:
            self.parts.append(clean)


def _plain_text(value: str, maximum: int = 20000) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception:
        return " ".join(value.split())[:maximum]
    return " ".join(" ".join(parser.parts).split())[:maximum]


def _get_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "NEXORA-X/0.48 (research discovery)",
    }, method="GET")

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        with build_opener(_NoRedirect).open(request, timeout=20) as response:
            raw = response.read(_MAX_RESPONSE + 1)
    except HTTPError as exc:
        raise RuntimeError(f"Crossref discovery returned HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("Crossref discovery service is unavailable") from None
    if len(raw) > _MAX_RESPONSE:
        raise RuntimeError("Crossref response exceeds 2 MiB")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("Crossref returned invalid JSON") from None
    if not isinstance(result, dict):
        raise RuntimeError("Crossref returned an invalid response")
    return result


def _get_xml(url: str) -> ET.Element:
    request = Request(url, headers={
        "Accept": "application/atom+xml, application/xml",
        "User-Agent": "NEXORA-X/0.48 (research discovery)",
    }, method="GET")

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        with build_opener(_NoRedirect).open(request, timeout=25) as response:
            raw = response.read(_MAX_RESPONSE + 1)
    except HTTPError as exc:
        raise RuntimeError(f"arXiv discovery returned HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("arXiv discovery service is unavailable") from None
    if len(raw) > _MAX_RESPONSE:
        raise RuntimeError("arXiv response exceeds 2 MiB")
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise RuntimeError("arXiv XML must not contain DTD or entity declarations")
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        raise RuntimeError("arXiv returned invalid XML") from None


def _validate_query(query: str) -> str:
    if not isinstance(query, str):
        raise ValueError("query must be text")
    cleaned = " ".join(query.split())
    if not 3 <= len(cleaned) <= 300 or _QUERY.search(cleaned):
        raise ValueError("query must contain 3 to 300 supported search characters")
    return cleaned


def _crossref_date(item: dict[str, Any]) -> str | None:
    for field in ("published-print", "published-online", "published", "created"):
        value = item.get(field)
        parts = value.get("date-parts") if isinstance(value, dict) else None
        if isinstance(parts, list) and parts and isinstance(parts[0], list):
            try:
                numbers = [int(part) for part in parts[0]]
                if len(numbers) >= 3:
                    return f"{numbers[0]:04d}-{numbers[1]:02d}-{numbers[2]:02d}"
                if len(numbers) == 2:
                    return f"{numbers[0]:04d}-{numbers[1]:02d}-01"
                if len(numbers) == 1:
                    return f"{numbers[0]:04d}-01-01"
            except (TypeError, ValueError):
                pass
    return None


def _crossref(query: str, limit: int) -> list[dict[str, Any]]:
    url = "https://api.crossref.org/works?" + urlencode({
        "query.bibliographic": query, "rows": limit,
        "select": "DOI,title,author,publisher,published,published-print,published-online,created,abstract,type,URL",
    })
    data = _get_json(url)
    message = data.get("message", {})
    rows = message.get("items", []) if isinstance(message, dict) else []
    results = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        doi = item.get("DOI")
        title_rows = item.get("title", [])
        title = title_rows[0] if isinstance(title_rows, list) and title_rows else ""
        if not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/[^\s]+", doi) or not isinstance(title, str) or not title.strip():
            continue
        authors = []
        for author in item.get("author", [])[:12] if isinstance(item.get("author"), list) else []:
            if isinstance(author, dict):
                name = " ".join(part for part in (author.get("given"), author.get("family")) if isinstance(part, str))
                if name:
                    authors.append(name[:120])
        abstract = item.get("abstract", "")
        abstract = _plain_text(abstract) if isinstance(abstract, str) else ""
        if not abstract:
            abstract = "Publisher record contains no abstract. Title and bibliographic metadata only: " + title.strip()
        results.append({
            "provider": "crossref", "external_id": doi,
            "title": title.strip()[:300], "url": "https://doi.org/" + quote(doi, safe="/."),
            "publisher": str(item.get("publisher") or "Crossref indexed publisher")[:200],
            "source_type": str(item.get("type") or "journal-article")[:80],
            "published_at": _crossref_date(item),
            "authors": authors, "evidence_text": abstract[:30000],
            "provenance": "crossref_api",
        })
    return results


def _arxiv(query: str, limit: int) -> list[dict[str, Any]]:
    search = "all:" + query
    url = "https://export.arxiv.org/api/query?" + urlencode({
        "search_query": search, "start": 0, "max_results": limit,
        "sortBy": "relevance", "sortOrder": "descending",
    })
    root = _get_xml(url)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results = []
    for entry in root.findall("atom:entry", ns):
        entry_id = (entry.findtext("atom:id", default="", namespaces=ns)).strip()
        match = re.search(r"/abs/([^/?#]+)", entry_id)
        external_id = match.group(1) if match else ""
        if not _ARXIV_ID.fullmatch(external_id):
            continue
        title = _plain_text(entry.findtext("atom:title", default="", namespaces=ns), 300)
        summary = _plain_text(entry.findtext("atom:summary", default="", namespaces=ns), 30000)
        if not title or not summary:
            continue
        authors = [
            _plain_text(node.findtext("atom:name", default="", namespaces=ns), 120)
            for node in entry.findall("atom:author", ns)[:12]
        ]
        authors = [name for name in authors if name]
        published = entry.findtext("atom:published", default="", namespaces=ns)
        results.append({
            "provider": "arxiv", "external_id": external_id,
            "title": title, "url": "https://arxiv.org/abs/" + external_id.split("v")[0],
            "publisher": "arXiv", "source_type": "preprint",
            "published_at": published[:64] if published else None,
            "authors": authors, "evidence_text": summary,
            "provenance": "arxiv_api",
        })
    return results


def search_publications(provider: str, query: str, limit: int = 10) -> dict[str, Any]:
    selected_query = _validate_query(query)
    if provider not in {"crossref", "arxiv"}:
        raise ValueError("provider must be crossref or arxiv")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
        raise ValueError("limit must be between 1 and 10")
    items = _crossref(selected_query, limit) if provider == "crossref" else _arxiv(selected_query, limit)
    return {
        "provider": provider, "query": selected_query, "count": len(items),
        "items": items,
        "notice": "Search metadata is supplied by the external index. Review the original publication before relying on any claim.",
    }
