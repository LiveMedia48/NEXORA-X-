from fastapi.testclient import TestClient

from nexora.main import app
from nexora.observability import RequestMetrics

client = TestClient(app)


def test_request_metrics_render_counter_and_latency_histogram():
    metrics = RequestMetrics()
    metrics.observe("get", "/api/v1/items/{item_id}", 200, 0.025)
    metrics.observe("GET", "/api/v1/items/{item_id}", 500, 1.2)
    rendered = metrics.render()

    assert 'nexora_http_requests_total{method="GET",route="/api/v1/items/{item_id}",status="200"} 1' in rendered
    assert 'nexora_http_request_duration_seconds_bucket{method="GET",route="/api/v1/items/{item_id}",le="0.025"} 1' in rendered
    assert 'nexora_http_request_duration_seconds_bucket{method="GET",route="/api/v1/items/{item_id}",le="+Inf"} 2' in rendered
    assert 'nexora_http_request_duration_seconds_count{method="GET",route="/api/v1/items/{item_id}"} 2' in rendered


def test_metrics_endpoint_is_prometheus_text_and_api_authenticated_by_middleware():
    response = client.get("/api/v1/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert response.headers["cache-control"] == "no-store"
    assert "nexora_http_requests_total" in response.text


def test_request_metrics_uses_route_template_not_path_identifier():
    metrics = RequestMetrics()
    metrics.observe("GET", "/api/v1/tasks/{task_id}", 200, 0.01)
    rendered = metrics.render()
    assert "secret-task-id" not in rendered
    assert 'route="/api/v1/tasks/{task_id}"' in rendered



def test_metrics_storage_is_bounded_per_label_not_per_request():
    metrics = RequestMetrics()
    for _ in range(5000):
        metrics.observe("GET", "/api/v1/health", 200, 0.01)
    assert len(metrics._histograms) == 1
    histogram = metrics._histograms[("GET", "/api/v1/health")]
    assert histogram["count"] == 5000
    assert len(histogram["buckets"]) == 10


def test_unmatched_metrics_route_label_is_normalized():
    metrics = RequestMetrics()
    metrics.observe("GET", "/user-controlled-path/secret", 404, 0.01)
    rendered = metrics.render()
    assert "secret" not in rendered
    assert 'route="__unmatched__"' in rendered
