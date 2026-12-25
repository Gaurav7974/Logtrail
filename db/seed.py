import random
from datetime import datetime, time, timedelta

from faker import Faker

from app.db import one, transaction
from app.services.reservations import price, today


def seed() -> None:
    rng = random.Random(42)
    fake = Faker("en_US")
    fake.seed_instance(42)
    day = today()
    with transaction() as cur:
        if one(cur, "SELECT id FROM rooms LIMIT 1") or one(
            cur, "SELECT id FROM guests LIMIT 1"
        ):
            raise SystemExit(
                "Existing inventory preserved. Seed requires an empty database."
            )
        cur.executemany(
            "INSERT INTO guests(id,first_name,last_name,email,phone,created_at) VALUES(%s,%s,%s,%s,%s,%s)",
            [
                (
                    i,
                    fake.first_name(),
                    fake.last_name(),
                    f"stay{i}@example.com",
                    f"70000{i:05}",
                    day - timedelta(days=850),
                )
                for i in range(1, 5001)
            ],
        )
        rates = [0] + [1800, 2400, 3600] * 100
        cur.executemany(
            "INSERT INTO rooms(id,room_number,room_type,nightly_rate) VALUES(%s,%s,%s,%s)",
            [
                (
                    i,
                    str(100 + i),
                    ["Courtyard", "Harbour", "Suite"][(i - 1) % 3],
                    rates[i],
                )
                for i in range(1, 301)
            ],
        )
        for block in range(50):
            bookings, payments, refunds, ledger = [], [], [], []
            for j in range(block * 1000, block * 1000 + 1000):
                i = j + 1
                room = j % 300 + 1
                arrival = day + timedelta(days=(j // 300) * 4 - 610 + room % 4)
                nights = rng.randint(1, 3)
                departure = arrival + timedelta(days=nights)
                created = datetime.combine(arrival - timedelta(days=65), time(6))
                paid = created + timedelta(minutes=5)
                cancelled = rng.randrange(20) == 0
                pending = not cancelled and arrival > day and rng.randrange(4) == 1
                status = (
                    "CHECKED_OUT"
                    if departure < day
                    else "CHECKED_IN"
                    if arrival < day
                    else "CONFIRMED"
                )
                if pending:
                    status = "PENDING"
                if cancelled:
                    status = "CANCELLED"
                amount = price(rates[room], nights)
                stop = paid + timedelta(hours=2) if cancelled else None
                bookings.append(
                    (
                        i,
                        f"HD-{i:06}",
                        rng.randint(1, 5000),
                        room,
                        arrival,
                        departure,
                        rates[room],
                        amount,
                        status,
                        created,
                        stop or paid,
                        stop,
                    )
                )
                if pending and i % 13:
                    continue
                key = f"seed-{i}"
                ref = f"pay-{i}"
                payments.append(
                    (
                        i,
                        i,
                        amount,
                        "FAILED" if pending else "SUCCESS",
                        key,
                        ref,
                        paid,
                        None if pending else paid,
                    )
                )
                ledger.append(
                    (
                        ref,
                        key,
                        "CHARGE",
                        amount,
                        "DECLINED" if pending else "SUCCESS",
                        paid,
                    )
                )
                if cancelled:
                    refunds.append(
                        (
                            i,
                            i,
                            amount,
                            "SUCCESS",
                            "Cancellation",
                            f"back-{i}",
                            stop,
                            stop,
                        )
                    )
                    ledger.append(
                        (f"back-{i}", f"fixture-{i}", "REFUND", amount, "SUCCESS", stop)
                    )
            cur.executemany(
                "INSERT INTO reservations(id,booking_ref,guest_id,room_id,check_in,check_out,nightly_rate,total_amount,status,created_at,updated_at,cancelled_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                bookings,
            )
            cur.executemany(
                "INSERT INTO payments(id,reservation_id,amount,status,idempotency_key,gateway_txn_id,created_at,paid_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                payments,
            )
            cur.executemany(
                "INSERT INTO refunds(reservation_id,payment_id,amount,status,reason,gateway_refund_id,created_at,processed_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                refunds,
            )
            cur.executemany(
                "INSERT INTO gateway_transactions(gateway_ref,idempotency_key,type,amount,status,created_at) VALUES(%s,%s,%s,%s,%s,%s)",
                ledger,
            )
    print("Created 50,000 stays for", day)


if __name__ == "__main__":
    seed()
