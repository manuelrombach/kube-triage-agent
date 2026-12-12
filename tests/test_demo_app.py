import json
import logging
import time

import pytest
from app import main as demo
from app.logging_config import JsonFormatter
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_fault_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "_spike_until", 0.0)
    monkeypatch.setattr(demo, "_oom_started", False)


def test_health_and_error_status_codes() -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/simulate-error").status_code == 500


def test_work_is_healthy_without_spike() -> None:
    assert client.get("/work").status_code == 200


def test_error_spike_makes_work_fail_for_window() -> None:
    resp = client.get("/error-spike", params={"duration_seconds": 30})
    assert resp.status_code == 202
    assert client.get("/work").status_code == 500


def test_error_spike_rejects_out_of_range_duration() -> None:
    assert client.get("/error-spike", params={"duration_seconds": 0}).status_code == 422
    assert client.get("/error-spike", params={"duration_seconds": 10_000}).status_code == 422


def test_oom_starts_allocation_once(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[bool] = []
    # Stub the allocator: the real one would eat memory during the test run.
    monkeypatch.setattr(demo, "_consume_memory", lambda: started.append(True))
    assert client.get("/oom").status_code == 202
    assert client.get("/oom").status_code == 409
    # Thread start is asynchronous; give it a moment before asserting.
    for _ in range(100):
        if started:
            break
        time.sleep(0.01)
    assert started == [True]


def test_json_formatter_includes_extra_fields() -> None:
    record = logging.LogRecord("x", logging.ERROR, "", 0, "boom", None, None)
    record.status = 500
    out = json.loads(JsonFormatter().format(record))
    assert out["message"] == "boom"
    assert out["status"] == 500
