"""Optional Qdrant vector backend using its REST API and strict endpoint policy."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import NAMESPACE_URL, uuid5
from typing import Any

_MAX_RESPONSE = 2 * 1024 * 1024


class QdrantHTTPError(RuntimeError):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"Qdrant returned HTTP {status}")


class QdrantVectorStore:
    def __init__(self) -> None:
        self.base_url = os.getenv("NEXORA_QDRANT_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("NEXORA_QDRANT_API_KEY", "")
        self.prefix = os.getenv("NEXORA_QDRANT_COLLECTION_PREFIX", "nexora").strip().lower()
        parsed = urlparse(self.base_url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {"", "/"}):
            raise ValueError("NEXORA_QDRANT_URL must be an absolute HTTP(S) origin")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Qdrant HTTP is permitted only for loopback development")
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", self.prefix):
            raise ValueError("NEXORA_QDRANT_COLLECTION_PREFIX must be 1 to 32 safe characters")

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = None if payload is None else json.dumps(payload, allow_nan=False).encode("utf-8")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["api-key"] = self.api_key
        request = Request(self.base_url + path, data=body, headers=headers, method=method)

        class _NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, response_headers, newurl):
                return None

        try:
            opener = build_opener(_NoRedirect)
            with opener.open(request, timeout=15) as response:
                raw = response.read(_MAX_RESPONSE + 1)
        except HTTPError as exc:
            raise QdrantHTTPError(exc.code) from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError("Qdrant vector service is unavailable") from None
        if len(raw) > _MAX_RESPONSE:
            raise RuntimeError("Qdrant response exceeds 2 MiB")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError("Qdrant returned invalid JSON") from None
        if not isinstance(data, dict):
            raise RuntimeError("Qdrant returned an invalid response")
        return data

    def collection_name(self, index_name: str, dimensions: int,
                        embedding_provider: str | None = None,
                        embedding_model: str | None = None) -> str:
        identity = json.dumps(
            [index_name, dimensions, embedding_provider or "", embedding_model or ""],
            separators=(",", ":"), ensure_ascii=True,
        )
        suffix = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        return self.prefix + "_" + suffix

    def _ensure_collection(self, name: str, dimensions: int) -> None:
        try:
            self._request("GET", "/collections/" + name)
            return
        except QdrantHTTPError as exc:
            if exc.status != 404:
                raise
        try:
            self._request("PUT", "/collections/" + name, {
                "vectors": {"size": dimensions, "distance": "Cosine"}
            })
        except QdrantHTTPError as exc:
            if exc.status != 409:
                raise
            self._request("GET", "/collections/" + name)

    @staticmethod
    def _point_id(owner_id: str, index_name: str, document_id: str,
                  embedding_provider: str | None, embedding_model: str | None) -> str:
        identity = "|".join((owner_id, index_name, document_id,
                             embedding_provider or "", embedding_model or ""))
        return str(uuid5(NAMESPACE_URL, identity))

    def add_document(self, *, owner_id: str, index_name: str, document_id: str,
                     content: str, vector: list[float], metadata: dict[str, Any],
                     embedding_provider: str | None, embedding_model: str | None) -> dict[str, Any]:
        name = self.collection_name(index_name, len(vector), embedding_provider, embedding_model)
        self._ensure_collection(name, len(vector))
        point_id = self._point_id(owner_id, index_name, document_id,
                                  embedding_provider, embedding_model)
        existing = self._request("POST", f"/collections/{name}/points", {
            "ids": [point_id], "with_payload": False, "with_vector": False,
        }).get("result", [])
        if existing:
            raise ValueError("document_id already exists in this Qdrant index")
        created_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "owner_id": owner_id, "index_name": index_name,
            "document_id": document_id, "content": content,
            "metadata": metadata, "created_at": created_at,
            "embedding_provider": embedding_provider,
            "embedding_model": embedding_model,
        }
        self._request("PUT", f"/collections/{name}/points?wait=true", {
            "points": [{"id": point_id, "vector": vector, "payload": payload}]
        })
        return {
            "document_id": document_id, "index_name": index_name,
            "dimensions": len(vector), "metadata": metadata,
            "embedding_provider": embedding_provider, "embedding_model": embedding_model,
            "created_at": created_at, "storage": "qdrant",
        }

    def search(self, *, owner_id: str, index_name: str, vector: list[float],
               limit: int, embedding_provider: str | None = None,
               embedding_model: str | None = None) -> list[dict[str, Any]]:
        name = self.collection_name(index_name, len(vector), embedding_provider, embedding_model)
        try:
            self._request("GET", "/collections/" + name)
        except QdrantHTTPError as exc:
            if exc.status == 404:
                return []
            raise
        data = self._request("POST", f"/collections/{name}/points/search", {
            "vector": vector, "limit": limit, "with_payload": True,
            "filter": {"must": [
                {"key": "owner_id", "match": {"value": owner_id}},
                {"key": "index_name", "match": {"value": index_name}},
            ]},
        })
        results = []
        for hit in data.get("result", []):
            payload = hit.get("payload", {})
            results.append({
                "document_id": payload.get("document_id"),
                "index_name": payload.get("index_name", index_name),
                "content": payload.get("content", ""),
                "metadata": payload.get("metadata", {}),
                "created_at": payload.get("created_at", ""),
                "score": float(hit.get("score", 0.0)),
            })
        return results

    def index_info(self, *, owner_id: str, index_name: str,
                   dimensions: int, embedding_provider: str | None = None,
                   embedding_model: str | None = None) -> dict[str, Any]:
        name = self.collection_name(index_name, dimensions, embedding_provider, embedding_model)
        try:
            self._request("GET", "/collections/" + name)
        except QdrantHTTPError as exc:
            if exc.status == 404:
                return {"backend": "qdrant", "index_name": index_name,
                        "document_count": 0, "dimensions": [], "embedding_models": [],
                        "has_unlabelled_vectors": False}
            raise
        data = self._request("POST", f"/collections/{name}/points/count", {
            "exact": True, "filter": {"must": [
                {"key": "owner_id", "match": {"value": owner_id}},
                {"key": "index_name", "match": {"value": index_name}},
            ]},
        })
        count = int(data.get("result", {}).get("count", 0))
        models = ([{"provider": embedding_provider, "model": embedding_model}]
                  if count and embedding_provider and embedding_model else [])
        return {"backend": "qdrant", "index_name": index_name,
                "document_count": count, "dimensions": [dimensions] if count else [],
                "embedding_models": models,
                "has_unlabelled_vectors": bool(count and not models)}



    def delete_document(self, *, owner_id: str, index_name: str, document_id: str,
                        embedding_provider: str | None = None,
                        embedding_model: str | None = None) -> bool:
        """Delete matching points only when owner, index, document and model all match."""
        collections = self._request("GET", "/collections").get("result", {}).get("collections", [])
        matched = 0
        for item in collections:
            name = item.get("name", "")
            if not isinstance(name, str) or not name.startswith(self.prefix + "_"):
                continue
            filters = [
                {"key": "owner_id", "match": {"value": owner_id}},
                {"key": "index_name", "match": {"value": index_name}},
                {"key": "document_id", "match": {"value": document_id}},
            ]
            if embedding_provider is not None:
                filters.append({"key": "embedding_provider", "match": {"value": embedding_provider}})
            if embedding_model is not None:
                filters.append({"key": "embedding_model", "match": {"value": embedding_model}})
            count = self._request("POST", f"/collections/{name}/points/count", {
                "exact": True, "filter": {"must": filters},
            }).get("result", {}).get("count", 0)
            if int(count):
                self._request("POST", f"/collections/{name}/points/delete?wait=true", {
                    "filter": {"must": filters},
                })
                matched += int(count)
        return matched > 0
