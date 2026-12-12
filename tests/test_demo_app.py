import json
import logging

from app.logging_config import JsonFormatter
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_and_error_status_codes() -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/simulate-error").status_code == 500


def test_json_formatter_includes_extra_fields() -> None:
    record = logging.LogRecord("x", logging.ERROR, "", 0, "boom", None, None)
    record.status = 500
    out = json.loads(JsonFormatter().format(record))
    assert out["message"] == "boom"
    assert out["status"] == 500
