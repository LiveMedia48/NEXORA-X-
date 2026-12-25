from __future__ import annotations

import pytest

from nexora.storage.postgres import PostgresApplicationStore
from nexora.storage.redis_limiter import RedisRateLimiter


def test_postgres_store_rejects_non_postgres_url():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        PostgresApplicationStore("sqlite:///local.db")


def test_postgres_store_validates_pool_bounds():
    with pytest.raises(ValueError, match="pool sizes"):
        PostgresApplicationStore("postgresql://user:pass@localhost/db", min_size=4, max_size=2)


def test_tenant_transaction_requires_valid_workspace():
    class FakePool:
        def connection(self):
            raise AssertionError("invalid workspace must fail before checkout")
    store = object.__new__(PostgresApplicationStore)
    store.pool = FakePool()
    with pytest.raises(ValueError, match="workspace_id"):
        with store.transaction(""):
            pass


def test_redis_limiter_hashes_identity_and_calls_atomic_script():
    class FakeRedis:
        def __init__(self):
            self.args = None
        def eval(self, *args):
            self.args = args
            return [0, 1, 1234]
    client = FakeRedis()
    limiter = RedisRateLimiter(client)
    assert limiter.allow("203.0.113.7", limit=10)
    assert client.args[0].lstrip().startswith("local t")
    assert "203.0.113.7" not in client.args[2]


def test_redis_limiter_rejects_invalid_limits():
    limiter = RedisRateLimiter(object())
    with pytest.raises(ValueError):
        limiter.allow("tenant-user", limit=0)
