import pytest
from app.telemetry import setup_telemetry
from fastapi import FastAPI

from agent.telemetry import init_tracing


def test_agent_tracing_disabled_without_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert init_tracing() is False


def test_demo_app_telemetry_disabled_without_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert setup_telemetry(FastAPI()) is False
