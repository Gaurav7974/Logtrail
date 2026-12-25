import json
import logging
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pymysql
import pytest

from app import db
from app.logging_setup import LOGGER_NAME, configure_logging, log_event, request_id_var
from app.services import guests


@pytest.fixture
def trace_file(tmp_path, monkeypatch):
    path = tmp_path / "private" / "events.log"
    monkeypatch.setenv("LOG_FILE", str(path))
    monkeypatch.setenv("LOG_TARGET", "file")
    logger = logging.getLogger(LOGGER_NAME)
    saved = logger.handlers[:]
    logger.handlers.clear()
    configure_logging()
    try:
        yield path
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers[:] = saved


def test_stdout_is_standalone(trace_file, monkeypatch, capsys):
    other = trace_file.parent / "absent" / "unwritable.log"
    monkeypatch.setenv("LOG_FILE", str(other))
    monkeypatch.setenv("LOG_TARGET", "stdout")
    configure_logging()
    log_event("request_start", email="private@example.com", api_key="secret")
    output = capsys.readouterr().out
    assert json.loads(output)["event"] == "request_start"
    assert "private" not in output and "secret" not in output
    assert not other.parent.exists()


def test_rollback_preserves_original_exception(trace_file, monkeypatch):
    conn = MagicMock()
    failure = pymysql.OperationalError(2006, "secret error detail")
    conn.cursor.return_value.__enter__.return_value.execute.side_effect = failure
    monkeypatch.setattr(db, "connect", lambda: conn)
    token = request_id_var.set("trace-42")
    try:
        with pytest.raises(pymysql.OperationalError) as caught:
            guests.create_guest(
                {
                    "first_name": "Synthetic",
                    "last_name": "Visitor",
                    "email": "visitor@example.com",
                    "phone": "7000000001",
                }
            )
    finally:
        request_id_var.reset(token)
    assert caught.value is failure
    conn.rollback.assert_called_once()
    conn.close.assert_called_once()
    line = trace_file.read_text()
    record = json.loads(line)
    assert record["request_id"] == "trace-42"
    assert record["event"] == "transaction_rollback"
    assert record["level"] == "WARNING"
    assert datetime.fromisoformat(record["ts"]).tzinfo == timezone.utc
    assert all(
        secret not in line
        for secret in ("secret", "Synthetic", "Visitor", "7000000001", "@")
    )


def test_request_privacy_and_validation(trace_file):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        secret = "opaque-private-canary"
        for route in ("/api/reservations/" + secret, "/" + secret):
            result = client.get(
                route + "?phone=7000000001",
                headers={"X-Request-ID": "invalid id", "Authorization": secret},
            )
            assert result.status_code in (400, 404)
            assert (
                result.json()["request_id"]
                == result.headers["X-Request-ID"]
                != "invalid id"
            )
        result = client.post(
            "/api/guests",
            json={"email": "private@example.com"},
            headers={"X-Request-ID": "manual-77"},
        )
        assert result.status_code == 400
        assert result.json()["request_id"] == "manual-77"
    text = trace_file.read_text()
    assert all(
        value not in text
        for value in ("7000000001", secret, "private@example.com", "invalid id")
    )
    records = [json.loads(line) for line in text.splitlines()]
    assert len(records) == 6
    for start, end in zip(records[::2], records[1::2], strict=True):
        assert start["request_id"] == end["request_id"]
        assert start["event"] == "request_start" and end["event"] == "request_end"
        assert end["level"] == "WARNING"
        assert end["error_code"] and end["duration_ms"] >= 0


def test_unexpected_failure_is_correlated(trace_file, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import reservations

    def fail(**kwargs):
        raise RuntimeError("private-exception-content")

    monkeypatch.setattr(reservations, "search_reservations", fail)
    result = TestClient(app).get("/api/reservations")
    assert result.status_code == 500
    assert "private-exception-content" not in result.text + trace_file.read_text()
    records = [json.loads(line) for line in trace_file.read_text().splitlines()]
    assert [row["event"] for row in records] == [
        "request_start",
        "unhandled_error",
        "request_end",
    ]
    assert all(row["request_id"] == result.json()["request_id"] for row in records)
    assert records[-1]["level"] == "ERROR"


def test_demo_blocks_writes_and_private_paths(trace_file, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("APP_MODE", "demo")
    with TestClient(app) as client:
        for path in (
            "/logs/app.log",
            "/investigations/RCA-001.md",
            "/.env",
            "/static/../logs/app.log",
        ):
            assert client.get(path).status_code == 404
        for path in ("/api/guests", "/reservations/new", "/api/reservations/1/cancel"):
            assert client.post(path).status_code == 403
