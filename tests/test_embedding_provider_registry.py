"""Tests for the pluggable embedding adapter contract."""
import pytest

from nexora.ai.embeddings import (
    embed_text, register_embedding_provider, unregister_embedding_provider,
)


class DemoAdapter:
    def embed(self, text, model=None):
        return {"model": model or "demo-v1", "vector": [0.25, 0.5, 0.75]}


def test_custom_embedding_provider_register_embed_unregister():
    register_embedding_provider("demo-provider", DemoAdapter())
    try:
        result = embed_text("semantic memory", provider="demo-provider")
        assert result == {
            "provider": "demo-provider",
            "model": "demo-v1",
            "vector": [0.25, 0.5, 0.75],
        }
        with pytest.raises(ValueError, match="already registered"):
            register_embedding_provider("demo-provider", DemoAdapter())
    finally:
        assert unregister_embedding_provider("demo-provider")


def test_custom_provider_rejects_invalid_vectors():
    class InvalidAdapter:
        def embed(self, text, model=None):
            return {"model": "bad-v1", "vector": [float("nan")]}

    register_embedding_provider("bad-provider", InvalidAdapter())
    try:
        with pytest.raises(ValueError, match="finite"):
            embed_text("bad vector", provider="bad-provider")
    finally:
        unregister_embedding_provider("bad-provider")


def test_custom_provider_cannot_override_builtin():
    with pytest.raises(ValueError, match="cannot be overridden"):
        register_embedding_provider("openai", DemoAdapter())
