from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from secrets import token_hex
from typing import Any

from pymysql.cursors import DictCursor

from app.db import Problem, one, rows, transaction
from app.logging_setup import log_event

from .guests import insert_guest

IST = timezone(timedelta(hours=5, minutes=30))
IST_MINUTES = int(IST.utcoffset(None).total_seconds() // 60)
OVERLAP = """SELECT 1 FROM reservations b WHERE b.room_id=r.id
 AND b.status IN ('PENDING','CONFIRMED','CHECKED_IN') AND b.check_in<%s AND b.check_out>%s"""
SELECT = """SELECT b.*,r.room_number,r.room_type,g.first_name,g.last_name
 FROM reservations b JOIN rooms r ON r.id=b.room_id JOIN guests g ON g.id=b.guest_id"""


def today() -> date:
    return datetime.now(IST).date()


def day_start_utc(day: date) -> datetime:
    local_midnight = datetime.combine(day, time(), IST)
    return local_midnight.astimezone(timezone.utc).replace(tzinfo=None)


def price(rate: Decimal | int | str, nights: int) -> Decimal:
    return (Decimal(rate) * nights * Decimal("1.12")).quantize(
        Decimal(".01"), ROUND_HALF_UP
    )


def dates(start: date, end: date) -> int:
    if start >= end or start.year < 1000:
        raise Problem(400, "INVALID_DATES", "Choose a departure after arrival")
    return (end - start).days


def availability(check_in: date, check_out: date) -> dict[str, Any]:
    nights = dates(check_in, check_out)
    rooms = rows(
        f"SELECT * FROM rooms r WHERE NOT EXISTS ({OVERLAP}) ORDER BY r.id",
        (check_out, check_in),
    )
    return {
        "rooms": [
            dict(room, total_amount=price(room["nightly_rate"], nights))
            for room in rooms
        ]
    }


def book(
    guest_id: int | None,
    room_id: int,
    check_in: date,
    check_out: date,
    *,
    new_guest: dict[str, str] | None = None,
) -> dict[str, Any]:
    nights = dates(check_in, check_out)
    with transaction() as cur:
        room = one(cur, "SELECT * FROM rooms WHERE id=%s FOR UPDATE", (room_id,))
        if not room or (
            new_guest is None
            and not one(cur, "SELECT id FROM guests WHERE id=%s", (guest_id,))
        ):
            raise Problem(404, "MISSING_RECORD", "Room or guest not found")
        if one(
            cur,
            f"SELECT id FROM rooms r WHERE id=%s AND EXISTS ({OVERLAP})",
            (room_id, check_out, check_in),
        ):
            raise Problem(409, "ROOM_UNAVAILABLE", "Room is already booked")
        if new_guest is not None:
            guest_id = insert_guest(cur, new_guest)
        rate = room["nightly_rate"]
        total = price(rate, nights)
        if total > Decimal("99999999.99"):
            raise Problem(400, "STAY_TOO_LONG", "Total exceeds the booking limit")
        cur.execute(
            """INSERT INTO reservations(booking_ref,guest_id,room_id,check_in,check_out,nightly_rate,total_amount)
        VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (
                "HD-" + token_hex(5).upper(),
                guest_id,
                room_id,
                check_in,
                check_out,
                rate,
                total,
            ),
        )
        rid = cur.lastrowid
    log_event("reservation_created", reservation_id=rid)
    return detail(rid)


def search_reservations(
    *,
    ref: str | None = None,
    phone: str | None = None,
    last_name: str | None = None,
    start: date | None = None,
    end: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    if start and end and start > end:
        raise Problem(400, "INVALID_DATES", "Check the search range")
    conditions = []
    args = []
    for field, value in (
        ("b.booking_ref", ref),
        ("g.phone", phone),
        ("g.last_name", last_name),
    ):
        if value:
            conditions.append(field + " LIKE %s")
            args.append(value + "%")
    if start:
        conditions.append("b.check_in >= %s")
        args.append(start)
    if end:
        conditions.append("b.check_in <= %s")
        args.append(end)
    query = SELECT + (" WHERE " + " AND ".join(conditions) if conditions else "")
    result = rows(
        query + " ORDER BY b.id DESC LIMIT %s OFFSET %s",
        args + [page_size + 1, (page - 1) * page_size],
    )
    return {"items": result[:page_size], "page": page, "more": len(result) > page_size}


def find(cur: DictCursor, rid: int, lock: bool = False) -> dict[str, Any]:
    sql = "SELECT b.* FROM reservations b" if lock else SELECT
    row = one(cur, sql + " WHERE b.id=%s" + (" FOR UPDATE" if lock else ""), (rid,))
    if not row:
        raise Problem(404, "RESERVATION_NOT_FOUND", "Booking not found")
    return row


def detail(rid: int) -> dict[str, Any]:
    with transaction() as cur:
        booking = find(cur, rid)
        for table in ("payments", "refunds"):
            cur.execute(
                f"SELECT id,amount,status,created_at FROM {table} WHERE reservation_id=%s ORDER BY id",
                (rid,),
            )
            booking[table] = list(cur.fetchall())
        return booking


def advance(rid: int, target: str) -> dict[str, Any]:
    with transaction(reservation_id=rid) as cur:
        state = find(cur, rid, True)["status"]
        if (state, target) not in {
            ("CONFIRMED", "CHECKED_IN"),
            ("CHECKED_IN", "CHECKED_OUT"),
        }:
            raise Problem(
                409,
                "INVALID_TRANSITION",
                "This change is unavailable in the current state",
            )
        cur.execute("UPDATE reservations SET status=%s WHERE id=%s", (target, rid))
    log_event("reservation_updated", message=target, reservation_id=rid)
    return detail(rid)


def _revenue_entries(start: datetime, end: datetime) -> list[dict[str, Any]]:
    return rows(
        f"""SELECT b.id AS rid,b.booking_ref,p.id AS pid,p.paid_at+INTERVAL {IST_MINUTES} MINUTE AS moment,
        'Payment' AS kind,p.amount FROM payments p JOIN reservations b ON b.id=p.reservation_id
        WHERE p.status='SUCCESS' AND p.paid_at>=%s AND p.paid_at<%s
        UNION ALL SELECT b.id,b.booking_ref,f.payment_id,f.processed_at+INTERVAL {IST_MINUTES} MINUTE,
        'Refund',-f.amount FROM refunds f JOIN reservations b ON b.id=f.reservation_id
        WHERE f.status='SUCCESS' AND f.processed_at>=%s AND f.processed_at<%s ORDER BY moment DESC""",
        (start, end, start, end),
    )


def _settlement_total(
    table: str, column: str, start: datetime, end: datetime
) -> tuple[Decimal, int]:
    data = rows(
        f"""SELECT COUNT(*) AS n,COALESCE(SUM(amount),0.00) AS total FROM {table}
        WHERE status='SUCCESS' AND {column}>=%s AND {column}<%s""",
        (start, end),
    )[0]
    return data["total"], data["n"]


def revenue(day: date, *, with_entries: bool = False) -> dict[str, Any]:
    if day.year < 1000 or day == date.max:
        raise Problem(400, "INVALID_DATE", "Select a supported business date")
    start = day_start_utc(day)
    end = start + timedelta(days=1)
    result = {"date": day}
    if with_entries:
        entries = _revenue_entries(start, end)
        result["entries"] = entries
        for kind, name in (("Payment", "payments"), ("Refund", "refunds")):
            amounts = [row["amount"] for row in entries if row["kind"] == kind]
            result[name + "_total"] = abs(sum(amounts, Decimal("0.00")))
            result[name + "_count"] = len(amounts)
    else:
        for name, column in (("payments", "paid_at"), ("refunds", "processed_at")):
            total, count = _settlement_total(name, column, start, end)
            result[name + "_total"] = total
            result[name + "_count"] = count
    result["net_total"] = result["payments_total"] - result["refunds_total"]
    return result
