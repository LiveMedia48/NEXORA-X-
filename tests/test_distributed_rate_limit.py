from hashlib import sha256

import pytest

from nexora import main
from nexora.config import settings
from nexora.storage.redis_limiter import RedisRateLimiter


class FakeRedis:
    def __init__(self, counts=None, error=None):
        self.counts = list(counts or [])
        self.error = error
        self.calls = []

    def eval(self, script, key_count, key, window_ms, member, limit):
        self.calls.append((script, key_count, key, window_ms, member, limit))
        if self.error:
            raise self.error
        return self.counts.pop(0)


def test_redis_rate_limit_uses_atomic_sliding_window_and_shared_key(monkeypatch):
    fake = FakeRedis([0, 0, 1])
    monkeypatch.setattr(settings, "redis_url", "redis://redis.test/0")
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr(main, "_REDIS_CLIENT", fake)
    monkeypatch.setattr(main, "_REDIS_LIMITER", RedisRateLimiter(fake))
    main._REQUEST_BUCKETS.clear()

    assert main._rate_limited("203.0.113.7") is False
    assert main._rate_limited("203.0.113.7") is False
    assert main._rate_limited("203.0.113.7") is True
    assert all(call[1] == 1 for call in fake.calls)
    expected_key = "nexora:ratelimit:" + sha256(b"203.0.113.7").hexdigest()
    assert all(call[2] == expected_key for call in fake.calls)
    assert all(call[3] == 60_000 for call in fake.calls)
    assert all(call[5] == 2 for call in fake.calls)
    assert len({call[4] for call in fake.calls}) == 3


def test_local_rate_limit_remains_available_without_redis(monkeypatch):
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    main._REQUEST_BUCKETS.clear()
    assert main._rate_limited("198.51.100.1", now=100) is False
    assert main._rate_limited("198.51.100.1", now=101) is False
    assert main._rate_limited("198.51.100.1", now=102) is True
    assert main._rate_limited("198.51.100.1", now=161) is False
    main._REQUEST_BUCKETS.clear()


def test_configured_redis_failure_fails_closed(monkeypatch):
    fake = FakeRedis(error=ConnectionError("redis unavailable"))
    monkeypatch.setattr(settings, "redis_url", "redis://redis.test/0")
    monkeypatch.setattr(main, "_REDIS_CLIENT", fake)
    monkeypatch.setattr(main, "_REDIS_LIMITER", RedisRateLimiter(fake))
    monkeypatch.setattr(settings, "api_access_token", None)
    monkeypatch.setattr(settings, "app_env", "development")

    scope = {
        "type": "http", "method": "GET", "path": "/api/v1/capabilities",
        "query_string": b"", "headers": [],
        "client": ("127.0.0.1", 12345), "server": ("testserver", 80),
        "scheme": "http", "root_path": "",
    }
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    async def next_handler(_request):
        return JSONResponse({"unexpected": True})

    import asyncio
    response = asyncio.run(main.protect_api(Request(scope), next_handler))
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.headers["x-content-type-options"] == "nosniff"
