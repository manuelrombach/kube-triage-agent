"""OpenTelemetry setup: metrics + logs exported via OTLP/HTTP.

The endpoint comes from `OTEL_EXPORTER_OTLP_ENDPOINT`. In the cluster this is the in-cluster
collector (Grafana Alloy, `alloy.monitoring:4318`), which holds the Grafana Cloud credentials.
Without an endpoint, telemetry is disabled so local runs and tests need no network.
"""

import logging
import os

from fastapi import FastAPI
from opentelemetry import metrics
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource


def setup_telemetry(app: FastAPI) -> bool:
    """Wire OTel into the app. Returns False (no-op) if no OTLP endpoint is configured."""
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False

    resource = Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "demo-app")})

    # Metrics: FastAPIInstrumentor emits http.server.duration (latency) with
    # http.status_code / http.route attributes.
    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15_000)
    meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
    metrics.set_meter_provider(meter_provider)
    FastAPIInstrumentor.instrument_app(app, meter_provider=meter_provider)

    # Logs: bridge the stdlib logging records (incl. `extra=` fields) to OTLP.
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(logger_provider)
    logging.getLogger().addHandler(LoggingHandler(logger_provider=logger_provider))
    return True
