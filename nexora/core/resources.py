"""Bounded async execution budgets for plugins and provider adapters."""
from __future__ import annotations
import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar
T = TypeVar("T")

class ResourceLimitExceeded(TimeoutError):
    """Concurrency slot or operation deadline could not be met."""

class ResourceBudget:
    def __init__(self, *, max_concurrency: int = 16, acquire_timeout: float = 5.0):
        if max_concurrency < 1 or acquire_timeout <= 0: raise ValueError("resource limits must be positive")
        self.max_concurrency, self.acquire_timeout = max_concurrency, acquire_timeout
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._active = self._completed = self._rejected = 0

    @property
    def metrics(self) -> dict[str, int]:
        return {"max_concurrency": self.max_concurrency, "active": self._active, "completed": self._completed, "rejected": self._rejected}

    async def run(self, operation: Callable[[], Awaitable[T]], *, timeout: float) -> T:
        if timeout <= 0: raise ValueError("timeout must be positive")
        try: await asyncio.wait_for(self._semaphore.acquire(), timeout=self.acquire_timeout)
        except asyncio.TimeoutError as exc:
            self._rejected += 1
            raise ResourceLimitExceeded("concurrency capacity is exhausted") from exc
        self._active += 1
        try:
            try: result = await asyncio.wait_for(operation(), timeout=timeout)
            except asyncio.TimeoutError as exc: raise ResourceLimitExceeded("operation deadline exceeded") from exc
            self._completed += 1
            return result
        finally:
            self._active -= 1
            self._semaphore.release()
