import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.logs import api_pulse, p95, read_events


def test_demo_excludes_diagnostics_and_casework(monkeypatch):
    monkeypatch.setenv("APP_MODE", "demo")
    with TestClient(app) as client:
        for path in (
            "activity",
            "logs",
            "traces",
            "investigations",
            "payments",
            "payments/1",
        ):
            assert client.get("/" + path).status_code == 404


def test_log_filter_and_trace(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_MODE", "lab")
    with TestClient(app) as client:
        rid = "console-case-control"
        client.post("/api/reservations", json={}, headers={"X-Request-ID": rid})
        assert rid in client.get("/activity?code=4&method=POST").text
        assert rid not in client.get("/activity?code=2").text
        assert rid in client.get("/logs?level=WARNING").text
        trace = client.get("/traces", params={"rid": rid})
        assert trace.status_code == 200
        assert "VALIDATION_ERROR" in trace.text and "request_start" in trace.text
    path = tmp_path / "sample.log"
    path.write_text(
        "invalid\\n".replace("\\n", "\n")
        + json.dumps(
            {
                "ts": "2026-05-01T12:00:00Z",
                "event": "request_start",
                "request_id": "a",
                "level": "INFO",
            }
        )
    )
    monkeypatch.setenv("LOG_FILE", str(path))
    events, _ = read_events()
    assert len(events) == 1 and events[0]["line"] == 2
    monkeypatch.setenv("LOG_TARGET", "stdout")
    assert not read_events()[0]


@pytest.mark.parametrize(
    "values, expected",
    [([], None), ([5], 5), ([1, 2, 3], 3), (list(range(1, 21)), 19)],
)
def test_current_p95(values, expected):
    assert p95(values) == expected


def test_current_api_pulse_from_fixed_log(monkeypatch, tmp_path):
    path = tmp_path / "pulse.log"
    rows = [
        {
            "ts": "2026-05-01T10:00:00Z",
            "event": "request_end",
            "level": "INFO",
            "request_id": "a",
            "method": "GET",
            "path": "/api/reservations",
            "http_status": 200,
            "duration_ms": 10.0,
        },
        {
            "ts": "2026-05-01T10:00:01Z",
            "event": "request_end",
            "level": "ERROR",
            "request_id": "b",
            "method": "POST",
            "path": "/api/payments",
            "http_status": 500,
            "duration_ms": 30.0,
        },
        {
            "ts": "2026-05-01T10:00:02Z",
            "event": "request_end",
            "level": "INFO",
            "request_id": "c",
            "method": "GET",
            "path": "/health",
            "http_status": 200,
            "duration_ms": 5.0,
        },
        {
            "ts": "2026-05-01T10:00:03Z",
            "event": "request_end",
            "level": "WARNING",
            "request_id": "d",
            "method": "GET",
            "path": "/api/reservations",
            "http_status": 404,
            "duration_ms": 20.0,
        },
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows))
    monkeypatch.setenv("LOG_TARGET", "file")
    monkeypatch.setenv("LOG_FILE", str(path))
    pulse = api_pulse()
    assert pulse["count"] == 3
    assert pulse["client"] == 1
    assert pulse["server"] == 1
    assert pulse["last"]["request_id"] == "d"
    assert pulse["p95"] == 30.0
