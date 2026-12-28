"""Bounded asynchronous event fan-out with explicit backpressure reporting."""
from __future__ import annotations
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import uuid4

@dataclass(frozen=True, slots=True)
class Event:
    topic: str
    payload: Mapping[str, Any]
    event_id: str = field(default_factory=lambda: uuid4().hex)
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

@dataclass(frozen=True, slots=True)
class PublishResult:
    delivered: int
    dropped: int

class EventBus:
    def __init__(self, *, queue_size: int = 256):
        if queue_size < 1: raise ValueError("queue_size must be at least one")
        self._queue_size = queue_size
        self._subscribers: dict[str, set[asyncio.Queue[Event]]] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, topic: str) -> asyncio.Queue[Event]:
        if not topic or len(topic) > 200: raise ValueError("invalid event topic")
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._queue_size)
        async with self._lock: self._subscribers.setdefault(topic, set()).add(queue)
        return queue

    async def unsubscribe(self, topic: str, queue: asyncio.Queue[Event]) -> None:
        async with self._lock:
            subscribers = self._subscribers.get(topic)
            if subscribers is not None:
                subscribers.discard(queue)
                if not subscribers: self._subscribers.pop(topic, None)

    async def publish(self, event: Event) -> PublishResult:
        async with self._lock: subscribers = tuple(self._subscribers.get(event.topic, ()))
        delivered = dropped = 0
        for queue in subscribers:
            try: queue.put_nowait(event); delivered += 1
            except asyncio.QueueFull: dropped += 1
        return PublishResult(delivered, dropped)
