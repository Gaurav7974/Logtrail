"""Check portfolio isolation independently of the restricted demo mode."""

from fastapi.testclient import TestClient

from app.main import app
from app.services.logs import read_events


def test_portfolio_reads_only_recorded_requests(monkeypatch):
    monkeypatch.setenv("APP_MODE", "portfolio")
    with TestClient(app) as client:
        client.get("/activity", headers={"X-Request-ID": "private-visitor"})
        for path in ("/activity", "/logs", "/traces", "/investigations"):
            response = client.get(path)
            assert response.status_code == 200
            assert "private-visitor" not in response.text
        trace = client.get("/traces?rid=case-charge")
        assert "GATEWAY_TIMEOUT" in trace.text
        monkeypatch.setenv("LOG_TARGET", "stdout")
        events, _ = read_events()
        assert [e["http_status"] for e in events if e["event"] == "request_end"] == [
            201,
            504,
            504,
            200,
            200,
        ]


def test_portfolio_rejects_mutations(monkeypatch):
    monkeypatch.setenv("APP_MODE", "portfolio")
    with TestClient(app) as client:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for path in (
                "/api/reservations",
                "/reservations/new",
                "/api/payments/50001/verify",
            ):
                assert client.request(method, path).status_code == 403
