from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.services import logs, reservations
from db.init import install


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setenv("APP_MODE", "lab")
    monkeypatch.setenv("GATEWAY_MODE", "success")
    monkeypatch.setenv("DB_NAME", "harbor_test")
    install()
    with TestClient(app) as client:
        yield client


@pytest.fixture
def form(lab):
    with db.transaction() as cur:
        cur.execute(
            "INSERT INTO rooms(room_number,room_type,nightly_rate) VALUES(%s,'Double',2000)",
            (uuid4().hex[:12],),
        )
        room = cur.lastrowid
    day = reservations.today() + timedelta(days=10)
    return {
        "room_id": room,
        "check_in": str(day),
        "check_out": str(day + timedelta(days=2)),
        "first_name": "Lab",
        "last_name": "Operator",
        "email": uuid4().hex + "@example.com",
        "phone": "7000000002",
    }


def test_room_conflict_leaves_no_unattached_guest(lab, form):
    assert lab.post("/reservations/new", data=form).status_code == 200
    assert lab.post("/reservations/new", data=form).status_code == 409
    assert len(db.rows("SELECT id FROM guests WHERE email=%s", (form["email"],))) == 1


def test_payment_scope_and_refund_filter(lab, form):
    path = lab.post("/reservations/new", data=form).url.path
    rid = path.split("/")[-1]
    assert lab.post(path + "/pay", data={"key": uuid4().hex}).status_code == 200
    assert lab.post(path + "/cancel").status_code == 200
    history = lab.get("/payments", params={"rid": rid, "status": "FAILED"}).text
    assert "Net collected" in history and "No attempts match" in history
    assert "₹0.00" in history
    refund = db.rows("SELECT * FROM refunds WHERE reservation_id=%s", (rid,))[0]
    found = lab.get("/payments", params={"q": refund["gateway_refund_id"]})
    assert f"/payments/{refund['payment_id']}" in found.text
    assert lab.get("/payments?rid=0").status_code == 404


def test_repeated_header_separates_attempts(lab):
    headers = {"X-Request-ID": "review-repeat"}
    lab.get("/api/reservations", headers=headers)
    lab.post("/api/guests", headers=headers, json={})
    assert "Multiple requests" in lab.get("/traces?rid=review-repeat").text
    events, _ = logs.read_events()
    calls = [
        e
        for e in events
        if e["request_id"] == "review-repeat" and e["event"] == "request_end"
    ]
    assert len({e["occurrence"] for e in calls}) == 2
    for call in calls:
        response = lab.get(
            "/traces", params={"rid": "review-repeat", "run": call["occurrence"]}
        )
        assert response.status_code == 200
        assert call["path"] in response.text
        assert response.text.count("<code>request_end</code>") == 1


def test_filters_and_endpoint_latency(lab):
    lab.get("/api/reservations", headers={"X-Request-ID": "list-control"})
    lab.get("/health", headers={"X-Request-ID": "probe-control"})
    assert "probe-control" not in lab.get("/traces").text
    assert "probe-control" in lab.get("/traces?probes=true").text
    assert "list-control" in lab.get("/activity?order=slow").text
    assert "list-control" not in lab.get("/activity?until=2000-01-01T23:59").text
    assert lab.get("/logs?since=invalid").status_code == 400
    assert "Slowest trace" in lab.get("/activity").text


def test_settlements_sum_to_report(lab, form):
    path = lab.post("/reservations/new", data=form).url.path
    lab.post(path + "/pay", data={"key": uuid4().hex})
    lab.post(path + "/cancel")
    report = reservations.revenue(reservations.today(), with_entries=True)
    assert report["net_total"] == sum(row["amount"] for row in report["entries"])
    assert report["payments_count"] + report["refunds_count"] == len(report["entries"])
    assert lab.get("/reports/daily-revenue?date=9999-12-31").status_code == 400


@pytest.mark.parametrize(
    "mode,expected", [("decline", 409), ("timeout_after_charge", 504)]
)
def test_operator_gateway_outcomes(lab, form, monkeypatch, mode, expected):
    monkeypatch.setenv("GATEWAY_MODE", mode)
    booking = lab.post("/reservations/new", data=form)
    path = booking.url.path
    result = lab.post(
        path + "/pay", data={"key": uuid4().hex}, headers={"Accept": "text/html"}
    )
    assert result.status_code == expected
    assert "Review booking" in result.text
    rid = result.headers["X-Request-ID"]
    assert rid in result.text
    assert "gateway_response" in lab.get("/traces", params={"rid": rid}).text
    detail = lab.get(path)
    if mode == "decline":
        assert "Pay in full" in detail.text
    else:
        assert "Verify payment" in detail.text
        verified = lab.post(path + "/verify")
        assert verified.status_code == 200
        assert "action_id" in verified.url.params
        assert "Check in" in verified.text


def test_dashboard_queue_selection(lab):
    for key in ("recent", "arrivals", "departures", "pending"):
        response = lab.get("/", params={"queue": key, "days": 7})
        assert response.status_code == 200
        assert f'queue={key}#desk" aria-current="page"' in response.text
