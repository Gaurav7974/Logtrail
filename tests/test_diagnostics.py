import json

import pytest

from app.db import Problem
from app.services import diagnostics


def entry(ts, event, rid, occurrence, **values):
    return {
        "ts": ts,
        "event": event,
        "level": "INFO",
        "request_id": rid,
        "occurrence": occurrence,
        **values,
    }


LOG_LINES = [
    entry("2026-05-01T10:00:00Z", "request_start", "req-1", "run-a", method="GET"),
    entry(
        "2026-05-01T10:00:01Z",
        "payment_initiated",
        "req-1",
        "run-a",
        payment_id=7,
        message="Payment initiated",
    ),
    entry(
        "2026-05-01T10:00:02Z",
        "request_end",
        "req-1",
        "run-a",
        method="GET",
        path="/api/reservations",
        http_status=200,
        duration_ms=12.5,
    ),
    entry("2026-05-01T10:05:00Z", "request_start", "req-2", "run-b", method="POST"),
    entry(
        "2026-05-01T10:05:01Z",
        "request_end",
        "req-2",
        "run-b",
        method="POST",
        path="/api/payments",
        http_status=500,
        duration_ms=99.0,
        error_code="INTERNAL_ERROR",
    ),
    entry("2026-05-01T10:06:00Z", "request_start", "req-2", "run-c", method="GET"),
    entry(
        "2026-05-01T10:06:01Z",
        "request_end",
        "req-2",
        "run-c",
        method="GET",
        path="/health",
        http_status=200,
        duration_ms=1.0,
    ),
    entry(
        "2026-05-01T10:07:00Z",
        "reservation_created",
        "req-3",
        "run-d",
        reservation_id=5,
        message="Reservation created",
    ),
]


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    path = tmp_path / "fixed.log"
    path.write_text("\n".join(json.dumps(row) for row in LOG_LINES))
    monkeypatch.setenv("LOG_TARGET", "file")
    monkeypatch.setenv("LOG_FILE", str(path))


def select(section, **overrides):
    options = {
        "q": "",
        "level": "",
        "method": "",
        "code": "",
        "event": "",
        "rid": "",
        "probes": False,
        "booking": None,
        "payment": None,
        "run": "",
        "views": False,
        "offset": 1,
        "order": "",
        "since": "",
        "until": "",
    }
    options.update(overrides)
    payment = options.pop("payment")
    offset = options.pop("offset")
    return diagnostics.select(section, options, payment=payment, offset=offset)


def test_current_activity_default_filters(log_file):
    result = select("activity")
    assert result["count"] == 2
    assert [row["line"] for row in result["records"]] == [5, 3]
    assert result["more"] is False
    assert result["failures"] == 1
    assert result["p95"] == 99.0
    assert result["avg"] == 55.8
    assert [(group["count"], group["errors"]) for group in result["endpoints"]] == [
        (1, 1),
        (1, 0),
    ]
    assert result["ambiguous"] is False
    assert result["details"] == []
    assert result["note"].endswith("UTC")


def test_current_trace_reused_request_id_is_ambiguous(log_file):
    result = select("traces", rid="req-2")
    assert result["ambiguous"] is True
    assert result["details"] == []
    assert [row["line"] for row in result["records"]] == [7, 5]


def test_current_logs_search_and_window(log_file):
    result = select("logs", q="payment")
    assert result["count"] == 2
    assert [row["line"] for row in result["records"]] == [5, 2]
    windowed = select("logs", since="2026-05-01T10:05", until="2026-05-01T10:05")
    assert windowed["count"] == 2
    assert [row["line"] for row in windowed["records"]] == [5, 4]
    assert windowed["types"] == sorted(
        {
            "payment_initiated",
            "request_end",
            "request_start",
            "reservation_created",
        }
    )
    with pytest.raises(Problem):
        select("logs", since="not-a-date")
