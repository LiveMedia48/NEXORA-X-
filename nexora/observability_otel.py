"""Optional OpenTelemetry OTLP tracing and metrics export."""
from __future__ import annotations
from urllib.parse import urlparse

from nexora.config import settings
from nexora import __version__


def validate_otel_endpoint(value: str) -> str:
    parsed=urlparse(value)
    local=(parsed.hostname or "").lower() in {"localhost","127.0.0.1","::1"}
    allowed=parsed.scheme=="https" or (settings.app_env.lower()!="production" and parsed.scheme=="http" and local)
    if not allowed or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("OTEL_EXPORTER_OTLP_ENDPOINT must be HTTPS in production and contain no credentials/query")
    return value.rstrip("/")


def _headers() -> dict[str,str]:
    secret=settings.otel_exporter_otlp_headers
    raw=secret.get_secret_value() if secret else ""
    if len(raw)>8192: raise RuntimeError("OTEL_EXPORTER_OTLP_HEADERS is too large")
    headers={}
    for item in raw.split(","):
        if not item.strip(): continue
        if "=" not in item: raise RuntimeError("OTEL_EXPORTER_OTLP_HEADERS must be comma-separated key=value pairs")
        key,value=item.split("=",1)
        key=key.strip(); value=value.strip()
        if not key or not value or any(ch in key+value for ch in "\r\n"):
            raise RuntimeError("OTEL exporter header is invalid")
        headers[key]=value
    return headers


def configure_otel(app):
    endpoint=settings.otel_exporter_otlp_endpoint
    if not endpoint: return None
    base=validate_otel_endpoint(endpoint)
    try:
        from opentelemetry import metrics, trace
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError as exc:
        raise RuntimeError("Install OpenTelemetry support with pip install -e '.[observability]'") from exc
    headers=_headers()
    resource=Resource.create({
        "service.name":settings.otel_service_name,
        "service.version":__version__,
        "deployment.environment":settings.app_env,
    })
    tracer=TracerProvider(resource=resource)
    tracer.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=base+"/v1/traces",headers=headers,
                         timeout=settings.otel_export_timeout_seconds)))
    reader=PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=base+"/v1/metrics",headers=headers,
                           timeout=settings.otel_export_timeout_seconds),
        export_interval_millis=int(settings.otel_metric_export_interval_seconds*1000))
    meter=MeterProvider(resource=resource,metric_readers=[reader])
    trace.set_tracer_provider(tracer)
    metrics.set_meter_provider(meter)
    FastAPIInstrumentor.instrument_app(app,tracer_provider=tracer,meter_provider=meter,
                                       excluded_urls=r"health,ready,metrics")
    app.state.otel_tracer_provider=tracer
    app.state.otel_meter_provider=meter
    return {"tracer":tracer,"meter":meter}


def shutdown_otel(providers) -> None:
    if not providers: return
    for provider in providers.values():
        try: provider.force_flush(timeout_millis=5000)
        finally: provider.shutdown()
