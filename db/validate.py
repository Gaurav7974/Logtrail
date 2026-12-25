from app.db import rows
from app.services.reservations import price


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"Validation failed: {message}")


def validate() -> None:
    stays = rows("SELECT * FROM reservations WHERE id<=50000 ORDER BY room_id,check_in")
    check(len(stays) == 50000, f"expected 50000 seeded stays, found {len(stays)}")
    charges = {
        r["reservation_id"]: r
        for r in rows("SELECT * FROM payments WHERE reservation_id<=50000")
    }
    refunds = {
        r["reservation_id"]: r
        for r in rows("SELECT * FROM refunds WHERE reservation_id<=50000")
    }
    ledger = {r["gateway_ref"]: r for r in rows("SELECT * FROM gateway_transactions")}
    last = {}
    for b in stays:
        nights = (b["check_out"] - b["check_in"]).days
        check(
            nights > 0 and b["total_amount"] == price(b["nightly_rate"], nights),
            f"stay {b['id']} has an invalid total",
        )
        room = b["room_id"]
        check(
            room not in last or last[room] <= b["check_in"],
            f"room {room} is double booked at stay {b['id']}",
        )
        last[room] = b["check_out"]
        payment = charges.get(b["id"])
        if payment:
            settlement = ledger[payment["gateway_txn_id"]]
            check(
                settlement["type"] == "CHARGE",
                f"payment {payment['id']} is not a charge",
            )
            check(
                settlement["amount"] == payment["amount"] == b["total_amount"],
                f"payment {payment['id']} amount does not match",
            )
            check(
                settlement["status"]
                == ("SUCCESS" if payment["status"] == "SUCCESS" else "DECLINED"),
                f"payment {payment['id']} gateway status does not match",
            )
        if b["status"] == "PENDING":
            check(
                not payment or payment["status"] == "FAILED",
                f"pending stay {b['id']} has a settled payment",
            )
        else:
            check(payment["status"] == "SUCCESS", f"stay {b['id']} is not paid")
        refund = refunds.get(b["id"])
        if b["status"] == "CANCELLED":
            check(
                refund["payment_id"] == payment["id"],
                f"refund for stay {b['id']} points at another payment",
            )
            record = ledger[refund["gateway_refund_id"]]
            check(
                record["status"] == refund["status"] == "SUCCESS"
                and record["type"] == "REFUND",
                f"refund {refund['id']} gateway record does not match",
            )
            check(
                record["amount"] == refund["amount"] == payment["amount"],
                f"refund {refund['id']} amount does not match",
            )
        else:
            check(not refund, f"stay {b['id']} has an unexpected refund")
    print(
        f"Validated {len(stays)} seed stays, {len(charges)} attempts, {len(refunds)} refunds"
    )


if __name__ == "__main__":
    validate()
