"""Atomic Redis sliding-window limiter shared by API replicas."""
from __future__ import annotations

from hashlib import sha256
from typing import Any

_SCRIPT = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[1])
local maximum = tonumber(ARGV[2])
local member = ARGV[3]
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
local count = redis.call('ZCARD', KEYS[1])
if count >= maximum then
  redis.call('PEXPIRE', KEYS[1], window)
  return {1, count, now}
end
redis.call('ZADD', KEYS[1], now, member)
redis.call('PEXPIRE', KEYS[1], window)
return {0, count + 1, now}
"""


class RedisRateLimiter:
    def __init__(self, redis_client: Any, *, prefix: str = "nexora:ratelimit") -> None:
        self.client = redis_client
        self.prefix = prefix

    def allow(self, identity: str, *, limit: int, window_seconds: int = 60) -> bool:
        if not identity or not 1 <= limit <= 100000 or not 1 <= window_seconds <= 86400:
            raise ValueError("Invalid rate-limit identity, limit, or window")
        # Hash untrusted identifiers to avoid leaking IPs/emails in Redis key names.
        digest = sha256(identity.encode("utf-8")).hexdigest()
        key = f"{self.prefix}:{digest}"
        result = self.client.eval(
            _SCRIPT, 1, key, window_seconds * 1000, limit,
            self.client.client_id() if hasattr(self.client, "client_id") else digest + ":" + str(self.client.time()[1]),
        )
        return int(result[0]) == 0
