import os
import uuid
from hashlib import sha256

from nexora.storage.redis_limiter import RedisRateLimiter

import redis
import pytest

from nexora import main
from nexora.config import settings


def test_real_redis_sliding_window_is_shared_between_clients(monkeypatch):
    url = os.environ.get("REDIS_URL")
    if not url:
        pytest.skip("REDIS_URL is only configured in the dedicated Redis integration job")
    first_client = redis.Redis.from_url(url, decode_responses=True)
    second_client = redis.Redis.from_url(url, decode_responses=True)
    suffix = uuid.uuid4().hex
    client_ip = f"198.51.100.{int(suffix[:2], 16) % 250 + 1}-{suffix}"
    key = f"nexora:ratelimit:{sha256(client_ip.encode()).hexdigest()}"
    first_client.delete(key)

    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr(main, "_REDIS_CLIENT", first_client)
    monkeypatch.setattr(main, "_REDIS_LIMITER", RedisRateLimiter(first_client))

    assert main._rate_limited(client_ip) is False
    monkeypatch.setattr(main, "_REDIS_CLIENT", second_client)
    monkeypatch.setattr(main, "_REDIS_LIMITER", RedisRateLimiter(second_client))
    assert main._rate_limited(client_ip) is False
    assert main._rate_limited(client_ip) is True
    # Rejected requests must not be inserted into the window. Otherwise a
    # continuous stream of blocked requests can keep a client blocked forever.
    assert main._rate_limited(client_ip) is True

    assert first_client.zcard(key) == 2
    assert first_client.pttl(key) > 0
    first_client.delete(key)
