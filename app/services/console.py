from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app import db

from . import reservations as stays

ACTIVE = "b.status IN ('CONFIRMED','CHECKED_IN','CHECKED_OUT')"


def _int_or_minus1(q: str) -> int:
    return int(q) if q.isascii() and q.isdigit() and len(q) < 11 else -1


def _page(query: str, args: list[object], offset: int) -> dict[str, Any]:
    data = db.rows(query + " LIMIT 16 OFFSET %s", args + [(offset - 1) * 15])
    return {"records": data[:15], "more": len(data) > 15}


def _net_by_day(start: datetime, end: datetime) -> dict[date, Decimal]:
    totals = Counter()
    for table, column, sign in (
        ("payments", "paid_at", 1),
        ("refunds", "processed_at", -1),
    ):
        rows = db.rows(
            f"""SELECT DATE({column}+INTERVAL {stays.IST_MINUTES} MINUTE) AS d,SUM(amount) AS total
            FROM {table} WHERE status='SUCCESS' AND {column}>=%s AND {column}<%s GROUP BY d""",
            (start, end),
        )
        for row in rows:
            totals[row["d"]] += sign * row["total"]
    return totals


def _attempts_by_day(
    start: datetime, end: datetime
) -> tuple[dict[date, int], dict[date, int]]:
    attempts = Counter()
    successes = Counter()
    for row in db.rows(
        f"""SELECT DATE(created_at+INTERVAL {stays.IST_MINUTES} MINUTE) AS d,COUNT(*) AS n,SUM(status='SUCCESS') AS ok
        FROM payments WHERE created_at>=%s AND created_at<%s GROUP BY d""",
        (start, end),
    ):
        attempts[row["d"]] = row["n"]
        successes[row["d"]] = int(row["ok"])
    return attempts, successes


def overview(days: int) -> dict[str, Any]:
    end = stays.today()
    start = end - timedelta(days=days - 1)
    dates = [start + timedelta(days=i) for i in range(days)]
    bookings = db.rows(
        f"""SELECT check_in,check_out,COUNT(*) AS n FROM reservations b
        WHERE {ACTIVE} AND check_out>=%s AND check_in<=%s GROUP BY check_in,check_out""",
        (start, end),
    )
    arrivals = Counter()
    departures = Counter()
    lengths = Counter()
    for booking in bookings:
        check_in = booking["check_in"]
        check_out = booking["check_out"]
        count = booking["n"]
        arrivals[check_in] += count
        departures[check_out] += count
        if check_in >= start:
            lengths[min(4, (check_out - check_in).days)] += count
    occupied = sum(booking["n"] for booking in bookings if booking["check_in"] < start)
    business_start = stays.day_start_utc(start)
    limit = business_start + timedelta(days=days)
    amounts = _net_by_day(business_start, limit)
    attempts, successes = _attempts_by_day(business_start, limit)
    series = []
    for day in dates:
        occupied += arrivals[day] - departures[day]
        series.append(
            {
                "day": str(day),
                "label": day.strftime("%d %b"),
                "occupied": occupied,
                "arrivals": arrivals[day],
                "departures": departures[day],
                "paid": round(100 * successes[day] / attempts[day], 1)
                if attempts[day]
                else None,
                "net": float(amounts[day]),
            }
        )
    total = sum(lengths.values())
    attempts_total = sum(attempts.values())
    rate = (
        round(100 * sum(successes.values()) / attempts_total, 1)
        if attempts_total
        else None
    )
    return {
        "series": series,
        "days": days,
        "start": start,
        "end": end,
        "lengths": [lengths[i] for i in range(1, 5)],
        "total": total,
        "rate": rate,
        "attempts": attempts_total,
        "departures": sum(x["departures"] for x in series),
        "net": sum(amounts.values()),
    }


def inventory(
    q: str,
    status: str,
    start: date | None,
    end: date | None,
    period: str,
    nights: str,
    offset: int,
) -> dict[str, Any]:
    conditions = []
    args = []
    if q:
        conditions.append(
            "(b.booking_ref LIKE %s OR g.last_name LIKE %s OR g.first_name LIKE %s OR g.phone LIKE %s OR r.room_number=%s OR b.id=%s)"
        )
        args.extend([q + "%"] * 4 + [q, _int_or_minus1(q)])
    if status == "active":
        conditions.append(ACTIVE)
    elif status:
        conditions.append("b.status=%s")
        args.append(status)
    if nights:
        conditions.append("LEAST(4,DATEDIFF(b.check_out,b.check_in))=%s")
        args.append(nights)
    if start and end and start > end:
        raise db.Problem(
            400, "INVALID_RANGE", "Choose an end date on or after the start"
        )
    if start:
        conditions.append(
            {"departure": "b.check_out >= %s", "occupied": "b.check_out > %s"}.get(
                period, "b.check_in >= %s"
            )
        )
        args.append(start)
    if end:
        conditions.append(
            "b.check_out <= %s" if period == "departure" else "b.check_in <= %s"
        )
        args.append(end)
    query = stays.SELECT + (" WHERE " + " AND ".join(conditions) if conditions else "")
    return _page(query + " ORDER BY b.id DESC", args, offset)


def payments(
    q: str, status: str, offset: int, rid: int | None, days: int
) -> dict[str, Any]:
    conditions = []
    args = []
    if days:
        first = stays.today() - timedelta(days=days - 1)
        conditions.append(
            f"DATE(p.created_at+INTERVAL {stays.IST_MINUTES} MINUTE) BETWEEN %s AND %s"
        )
        args.extend((first, stays.today()))
    if rid is not None:
        conditions.append("b.id=%s")
        args.append(rid)
    if status:
        conditions.append("p.status=%s")
        args.append(status)
    if q:
        conditions.append(
            "(b.booking_ref LIKE %s OR p.id=%s OR p.gateway_txn_id=%s OR p.id IN (SELECT payment_id FROM refunds WHERE gateway_refund_id=%s))"
        )
        args.extend([q + "%", _int_or_minus1(q), q, q])
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return _page(
        """SELECT p.id,p.status,p.amount,p.created_at,p.gateway_txn_id,b.booking_ref,b.id AS rid
       FROM payments p JOIN reservations b ON p.reservation_id=b.id"""
        + where
        + " ORDER BY p.id DESC",
        args,
        offset,
    )


def settlement(pid: int) -> dict[str, Any]:
    payment = db.rows(
        """SELECT p.*,b.booking_ref FROM payments p JOIN reservations b ON b.id=p.reservation_id WHERE p.id=%s""",
        (pid,),
    )
    if not payment:
        raise db.Problem(404, "NOT_FOUND", "No such payment")
    p = payment[0]
    refunds = db.rows("SELECT * FROM refunds WHERE payment_id=%s", (pid,))
    ledger = db.rows(
        """SELECT gateway_ref,type,amount,status,created_at FROM gateway_transactions
       WHERE (type='CHARGE' AND idempotency_key=%s) OR gateway_ref IN
       (SELECT gateway_refund_id FROM refunds WHERE payment_id=%s) ORDER BY id""",
        (p["idempotency_key"], pid),
    )
    return {
        "payment": p,
        "refunds": refunds,
        "ledger": ledger,
        "selected": stays.detail(p["reservation_id"]),
    }
