"""Reproduce the recorded timeout on a freshly seeded portfolio database."""

import os
from datetime import timedelta

from fastapi.testclient import TestClient

from app.db import rows
from app.services.reservations import today


def reproduce() -> None:
    if os.environ.get("APP_MODE") != "portfolio":
        raise SystemExit("Run only against the dedicated portfolio database.")
    if rows("SELECT id FROM reservations WHERE id > 50000 LIMIT 1"):
        raise SystemExit("Expected a fresh seed without additional reservations.")
    os.environ.update(
        APP_MODE="lab", GATEWAY_MODE="timeout_after_charge", LOG_TARGET="stdout"
    )
    from app.main import app

    arrival = today() + timedelta(days=90)
    with TestClient(app) as client:
        booking = client.post(
            "/api/reservations",
            headers={"X-Request-ID": "case-book"},
            json={
                "guest_id": 1,
                "room_id": 1,
                "check_in": arrival.isoformat(),
                "check_out": (arrival + timedelta(days=2)).isoformat(),
            },
        )
        booking.raise_for_status()
        if booking.json()["id"] != 50001:
            raise RuntimeError("Unexpected booking ID")
        path = "/api/reservations/50001/payments"
        for step in ("charge", "replay"):
            result = client.post(
                path,
                headers={"X-Request-ID": f"case-{step}", "Idempotency-Key": "case-001"},
            )
            if (
                result.status_code != 504
                or result.json()["error"]["code"] != "GATEWAY_TIMEOUT"
            ):
                raise RuntimeError("Expected an unresolved charge")
        attempts = rows(
            "SELECT id, status, amount FROM payments WHERE reservation_id=50001"
        )
        ledger = rows(
            "SELECT status, amount FROM gateway_transactions WHERE idempotency_key='case-001'"
        )
        print("Before verification", attempts, ledger)
        if (
            len(attempts) != 1
            or attempts[0]["status"] != "UNKNOWN"
            or len(ledger) != 1
            or ledger[0]["status"] != "SUCCESS"
            or ledger[0]["amount"] != attempts[0]["amount"]
        ):
            raise RuntimeError("Unexpected settlement evidence")
        pid = attempts[0]["id"]
        verified = client.post(
            f"/api/payments/{pid}/verify", headers={"X-Request-ID": "case-verify"}
        )
        verified.raise_for_status()
        final = client.post(
            path,
            headers={"X-Request-ID": "case-confirm", "Idempotency-Key": "case-001"},
        )
        final.raise_for_status()
        if (
            final.json()["reservation"]["status"] != "CONFIRMED"
            or final.json()["payment"]["status"] != "SUCCESS"
        ):
            raise RuntimeError("Payment did not reconcile")
        if (
            rows(
                "SELECT status, amount FROM gateway_transactions WHERE idempotency_key='case-001'"
            )
            != ledger
        ):
            raise RuntimeError("Unexpected additional charge")
        print("Confirmed", pid)


if __name__ == "__main__":
    reproduce()
