import hashlib
import re
from contextlib import contextmanager
from datetime import date

import pytest

from db import seed as seed_module

REFERENCE_DATE = date(2026, 12, 22)
EXPECTED_COUNTS = {
    "guests": 5000,
    "rooms": 300,
    "reservations": 50000,
    "payments": 49093,
    "refunds": 2464,
    "gateway_transactions": 51557,
}
EXPECTED_DIGESTS = {
    "guests": "e4498ee777deb60883013e41f8bf74c51f0761690e1980e75c0affa9080d8cdf",
    "rooms": "6ddc0e9440746b197680db23a4213c9893cea0ca9afe57f32228acbd39f8d835",
    "reservations": "978360d6fb42431ac70b6540aa93308ff89323d85a671d41de04d397fde9ceda",
    "payments": "d1d38bda0fe3392874f39d27bd27d1a8a9991a2a7b254bbb7a8da5339d8161de",
    "refunds": "a82f76ee23db5cebfd23ec38db6b2db74a1e4f4d0c5d707dc8c6321fdcf6b72c",
    "gateway_transactions": "c87c2771bd4d7b3bf18673495114110c973d0d62c803a0978a768b506a9d9710",
}
INSERT = re.compile(r"INSERT INTO (\w+)")


class RecordingCursor:
    def __init__(self):
        self.calls = []

    def execute(self, sql, args=()):
        self.calls.append((sql, tuple(args)))

    def executemany(self, sql, rows):
        self.calls.append((sql, [tuple(row) for row in rows]))


@contextmanager
def recording_transaction(cursor):
    yield cursor


@pytest.fixture
def seed_calls(monkeypatch):
    cursor = RecordingCursor()
    monkeypatch.setattr(
        seed_module, "transaction", lambda **ids: recording_transaction(cursor)
    )
    monkeypatch.setattr(seed_module, "one", lambda cur, sql, args=(): None)
    monkeypatch.setattr(seed_module, "today", lambda: REFERENCE_DATE)
    seed_module.seed()
    return cursor.calls


def by_table(calls):
    tables = {}
    for sql, rows in calls:
        tables.setdefault(INSERT.match(sql).group(1), []).extend(rows)
    return tables


def digest(rows):
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def columns_of(sql):
    match = re.match(r"INSERT INTO \w+\s*\(([^)]+)\)", sql)
    return [name.strip() for name in match.group(1).split(",")] if match else None


def test_current_seed_dataset(seed_calls):
    tables = by_table(seed_calls)
    for name, rows in tables.items():
        assert len(rows) == EXPECTED_COUNTS[name]
        assert digest(rows) == EXPECTED_DIGESTS[name], repr(rows[:1])
    assert set(tables) == set(EXPECTED_COUNTS)
    assert [INSERT.match(sql).group(1) for sql, _ in seed_calls[:4]] == [
        "guests",
        "rooms",
        "reservations",
        "payments",
    ]
    assert INSERT.match(seed_calls[-1][0]).group(1) == "gateway_transactions"
    for sql, rows in seed_calls:
        columns = columns_of(sql)
        if columns:
            assert all(len(row) == len(columns) for row in rows)
    reservation_sql = next(
        sql for sql, _ in seed_calls if INSERT.match(sql).group(1) == "reservations"
    )
    payment_sql = next(
        sql for sql, _ in seed_calls if INSERT.match(sql).group(1) == "payments"
    )
    assert columns_of(reservation_sql) == [
        "id",
        "booking_ref",
        "guest_id",
        "room_id",
        "check_in",
        "check_out",
        "nightly_rate",
        "total_amount",
        "status",
        "created_at",
        "updated_at",
        "cancelled_at",
    ]
    assert columns_of(payment_sql) == [
        "id",
        "reservation_id",
        "amount",
        "status",
        "idempotency_key",
        "gateway_txn_id",
        "created_at",
        "paid_at",
    ]
    assert tables["guests"][0] == (
        1,
        "Danielle",
        "Johnson",
        "stay1@example.com",
        "7000000001",
        date(2024, 8, 24),
    )
    assert tables["rooms"][-1] == (300, "400", "Suite", 3600)


def test_seed_refuses_non_empty_database(monkeypatch):
    cursor = RecordingCursor()
    monkeypatch.setattr(
        seed_module, "transaction", lambda **ids: recording_transaction(cursor)
    )
    monkeypatch.setattr(seed_module, "one", lambda cur, sql, args=(): {"id": 1})
    with pytest.raises(SystemExit, match="Existing inventory preserved"):
        seed_module.seed()
