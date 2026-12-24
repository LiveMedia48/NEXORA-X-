from __future__ import annotations

from io import BytesIO
from urllib.error import HTTPError, URLError
from unittest.mock import patch

import pytest

from nexora.diagnostics.load_test import _percentile, run_load_test, validate_target


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _size=-1):
        return b"ok"


def test_target_validation_rejects_credentials_fragments_and_non_http():
    for target in (
        "file:///etc/passwd",
        "ftp://localhost/file",
        "http://user:pass@localhost/health",
        "http://localhost/health#secret",
        "/health",
    ):
        with pytest.raises(ValueError):
            validate_target(target)


def test_percentile_uses_nearest_rank_and_empty_is_zero():
    assert _percentile([], 95) == 0
    assert _percentile([0.1, 0.2, 0.3, 0.4], 50) == 0.2
    assert _percentile([0.1, 0.2, 0.3, 0.4], 95) == 0.4


def test_load_test_reports_success_and_http_failures():
    def fake_urlopen(request, timeout):
        assert request.get_method() == "GET"
        assert timeout == 2
        if request.full_url.endswith("/bad"):
            raise HTTPError(request.full_url, 503, "unavailable", {}, BytesIO())
        return _Response()

    with patch("nexora.diagnostics.load_test.urlopen", side_effect=fake_urlopen):
        result = run_load_test("http://localhost/bad", requests=4, concurrency=2, timeout=2)
    assert result["requests"] == 4
    assert result["successful_2xx"] == 0
    assert result["failed"] == 4
    assert result["status_counts"] == {"503": 4}


def test_load_test_counts_transport_errors():
    with patch("nexora.diagnostics.load_test.urlopen", side_effect=URLError("offline")):
        result = run_load_test("http://localhost/health", requests=3, concurrency=1)
    assert result["failed"] == 3
    assert result["transport_errors"] == {"URLError": 3}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"requests": 0},
        {"requests": 100001},
        {"concurrency": 0},
        {"concurrency": 129},
        {"timeout": 0.01},
    ],
)
def test_load_test_rejects_unbounded_parameters(kwargs):
    with pytest.raises(ValueError):
        run_load_test("http://localhost/health", **kwargs)


def test_load_test_reports_success_and_passes_bearer_header():
    def fake_urlopen(request, timeout):
        assert request.get_header("Authorization") == "Bearer test-token"
        return _Response()

    with patch("nexora.diagnostics.load_test.urlopen", side_effect=fake_urlopen):
        result = run_load_test(
            "http://localhost/health", requests=2, concurrency=1, token="test-token"
        )
    assert result["successful_2xx"] == 2
    assert result["failed"] == 0
    assert result["status_counts"] == {"200": 2}
    assert result["requests_per_second"] >= 0


def test_load_test_rejects_header_injection_token():
    with pytest.raises(ValueError):
        run_load_test("http://localhost/health", token="bad\nheader")
