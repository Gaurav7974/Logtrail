from datetime import date
from decimal import Decimal

import pytest

from db import validate as validate_module


def make_stays(total_amount):
    return [
        {
            "id": 1,
            "room_id": 1,
            "check_in": date(2026, 1, 1),
            "check_out": date(2026, 1, 3),
            "nightly_rate": Decimal("1000.00"),
            "total_amount": total_amount,
            "status": "PENDING",
        }
    ] * 50000


def fake_rows(query, args=()):
    return make_stays(Decimal("1.00")) if "FROM reservations" in query else []


def test_validate_rejects_bad_total(monkeypatch):
    monkeypatch.setattr(validate_module, "rows", fake_rows)
    with pytest.raises(SystemExit, match="Validation failed"):
        validate_module.validate()
