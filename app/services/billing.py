import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from app import gateway
from app.db import Problem, lock_key, one, transaction
from app.logging_setup import log_event

from .reservations import IST, detail, find, price


def outcome(rid: int, pid: int) -> dict[str, Any]:
    booking = detail(rid)
    payment = next(row for row in booking["payments"] if row["id"] == pid)
    if payment["status"] == "UNKNOWN":
        raise Problem(504, "GATEWAY_TIMEOUT", "Verify payment before retrying")
    if payment["status"] == "FAILED":
        raise Problem(409, "PAYMENT_DECLINED", "Payment declined")
    if payment["status"] == "PENDING":
        raise Problem(409, "PAYMENT_PENDING", "Payment in progress")
    return {"payment": payment, "reservation": booking}


def _start_charge(rid: int, key: str) -> tuple[int, Decimal | None]:
    with transaction(reservation_id=rid) as cur:
        lock_key(cur, "intent:" + key)
        booking = find(cur, rid, True)
        prior = one(cur, "SELECT * FROM payments WHERE idempotency_key=%s", (key,))
        if prior:
            if prior["reservation_id"] != rid:
                raise Problem(409, "KEY_CONFLICT", "Key belongs to another booking")
            return prior["id"], None
        if booking["status"] != "PENDING" or one(
            cur,
            "SELECT id FROM payments WHERE reservation_id=%s AND status IN ('PENDING','UNKNOWN','SUCCESS')",
            (rid,),
        ):
            raise Problem(
                409,
                "PAYMENT_BLOCKED",
                "Check the existing booking and payment status",
            )
        cur.execute(
            "INSERT INTO payments(reservation_id,amount,idempotency_key) VALUES(%s,%s,%s)",
            (rid, booking["total_amount"], key),
        )
        return cur.lastrowid, booking["total_amount"]


def charge(rid: int, key: str | None) -> dict[str, Any]:
    if not key or not re.fullmatch(r"[!-~]{1,128}", key):
        raise Problem(400, "INVALID_KEY", "Provide a printable Idempotency-Key")
    pid, amount = _start_charge(rid, key)
    if amount is None:
        log_event("payment_replayed", reservation_id=rid, payment_id=pid)
        return outcome(rid, pid)
    log_event("payment_initiated", reservation_id=rid, payment_id=pid)
    result = gateway.charge(key, amount)
    return finalize(rid, pid, result)


def payment_state(result: dict[str, Any] | None) -> str:
    if not result:
        return "UNKNOWN"
    return "SUCCESS" if result["status"] == "SUCCESS" else "FAILED"


def finalize(rid: int, pid: int, result: dict[str, Any] | None) -> dict[str, Any]:
    ids = {"reservation_id": rid, "payment_id": pid}
    state = payment_state(result)
    log_event(
        "gateway_response", "INFO" if state == "SUCCESS" else "WARNING", state, **ids
    )
    with transaction(**ids) as cur:
        booking = find(cur, rid, True)
        payment = one(cur, "SELECT * FROM payments WHERE id=%s FOR UPDATE", (pid,))
        changed = payment["status"] in ("PENDING", "UNKNOWN")
        if changed:
            if state == "SUCCESS":
                if (
                    booking["status"] != "PENDING"
                    or result["amount"] != booking["total_amount"]
                ):
                    raise Problem(409, "CONFLICT", "Payment does not match booking")
                cur.execute(
                    "UPDATE reservations SET status='CONFIRMED' WHERE id=%s", (rid,)
                )
            cur.execute(
                "UPDATE payments SET status=%s, gateway_txn_id=%s, paid_at=%s WHERE id=%s",
                (
                    state,
                    result["gateway_ref"] if result else None,
                    result["created_at"] if state == "SUCCESS" else None,
                    pid,
                ),
            )
    if changed:
        log_event("payment_updated", message=state, **ids)
        if state == "SUCCESS":
            log_event("reservation_updated", message="CONFIRMED", **ids)
    return outcome(rid, pid)


def verify(pid: int) -> dict[str, Any]:
    with transaction() as cur:
        payment = one(cur, "SELECT * FROM payments WHERE id=%s", (pid,))
    if not payment:
        raise Problem(404, "PAYMENT_NOT_FOUND", "Payment not found")
    rid = payment["reservation_id"]
    if payment["status"] in ("PENDING", "UNKNOWN"):
        result = gateway.lookup(payment["idempotency_key"])
        if result:
            return finalize(rid, pid, result)
    return outcome(rid, pid)


def verify_reservation(rid: int) -> None:
    open_payments = [
        payment
        for payment in detail(rid)["payments"]
        if payment["status"] in ("PENDING", "UNKNOWN")
    ]
    if not open_payments:
        raise Problem(409, "NO_OPEN_PAYMENT", "No unsettled payment to verify")
    for payment in open_payments:
        verify(payment["id"])


def refundable(
    arrival: date, now: datetime, paid: Decimal | int, rate: Decimal | int
) -> Decimal | int:
    cutoff = datetime.combine(arrival, time(14), IST) - timedelta(hours=48)
    if now <= cutoff:
        return paid
    return max(0, paid - price(rate, 1))


def cancel(rid: int) -> dict[str, Any]:
    ids = {"reservation_id": rid}
    amount = 0
    with transaction(**ids) as cur:
        booking = find(cur, rid, True)
        if booking["status"] not in ("PENDING", "CONFIRMED"):
            raise Problem(
                409, "RESERVATION_NOT_CANCELLABLE", "Booking cannot be cancelled"
            )
        payment = one(
            cur,
            "SELECT * FROM payments WHERE reservation_id=%s AND status IN ('PENDING','UNKNOWN','SUCCESS')",
            (rid,),
        )
        if payment:
            if payment["status"] != "SUCCESS":
                raise Problem(409, "UNSETTLED", "Verify payment before cancellation")
            now = one(cur, "SELECT UTC_TIMESTAMP() AS moment")["moment"]
            amount = refundable(
                booking["check_in"],
                now.replace(tzinfo=UTC),
                payment["amount"],
                booking["nightly_rate"],
            )
            if amount:
                cur.execute(
                    "INSERT INTO refunds(reservation_id,payment_id,amount,reason) VALUES(%s,%s,%s,'Cancellation')",
                    (rid, payment["id"], amount),
                )
                ids.update(payment_id=payment["id"], refund_id=cur.lastrowid)
        cur.execute(
            "UPDATE reservations SET status='CANCELLED',cancelled_at=UTC_TIMESTAMP() WHERE id=%s",
            (rid,),
        )
    log_event("reservation_updated", message="CANCELLED", **ids)
    if amount:
        log_event("refund_initiated", **ids)
        result = gateway.refund(f"refund-{ids['refund_id']}", amount)
        status = "SUCCESS" if result["status"] == "SUCCESS" else "FAILED"
        log_event("gateway_response", message=result["status"], **ids)
        with transaction(**ids) as cur:
            cur.execute(
                "UPDATE refunds SET status=%s,gateway_refund_id=%s,processed_at=UTC_TIMESTAMP() WHERE id=%s",
                (status, result["gateway_ref"], ids["refund_id"]),
            )
        log_event(
            "refund_result", "INFO" if status == "SUCCESS" else "ERROR", status, **ids
        )
    return {"reservation": detail(rid)}
