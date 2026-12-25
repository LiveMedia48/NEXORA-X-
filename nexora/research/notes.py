"""Local research note store for prototypes and experiments."""

from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4


class ResearchStore:
    def __init__(self) -> None:
        self._notes: dict[str, dict[str, str]] = {}
        self._lock = Lock()

    def create(self, title: str, body: str, tags: list[str] | None = None) -> dict[str, object]:
        if not title.strip() or not body.strip():
            raise ValueError("title and body are required")
        note = {
            "id": str(uuid4()),
            "title": title.strip(),
            "body": body.strip(),
            "tags": [tag.strip() for tag in (tags or []) if tag.strip()],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self._notes[note["id"]] = note  # type: ignore[assignment]
        return note

    def list(self, query: str | None = None) -> list[dict[str, object]]:
        with self._lock:
            notes = list(self._notes.values())
        if query:
            q = query.casefold()
            notes = [n for n in notes if q in n["title"].casefold() or q in n["body"].casefold()]
        return notes


research_store = ResearchStore()
