import os
import uuid

import redis

from nexora import main
from nexora.config import settings


def test_real_redis_sliding_window_is_shared_between_clients(monkeypatch):
    url = os.environ["REDIS_URL"]
    first_client = redis.Redis.from_url(url, decode_responses=True)
    second_client = redis.Redis.from_url(url, decode_responses=True)
    suffix = uuid.uuid4().hex
    client_ip = f"198.51.100.{int(suffix[:2], 16) % 250 + 1}-{suffix}"
    key = f"nexora:rate-limit:{client_ip}"
    first_client.delete(key)

    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr(main, "_REDIS_CLIENT", first_client)

    assert main._rate_limited(client_ip) is False
    monkeypatch.setattr(main, "_REDIS_CLIENT", second_client)
    assert main._rate_limited(client_ip) is False
    assert main._rate_limited(client_ip) is True

    assert first_client.zcard(key) == 3
    assert first_client.pttl(key) > 0
    first_client.delete(key)
