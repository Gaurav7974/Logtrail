import argparse
import math
import random
import sys
import time
from collections import Counter
from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import httpx

IST = timezone(timedelta(hours=5, minutes=30))


def local_origin(value: str) -> str:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL as exc:
        raise argparse.ArgumentTypeError("Invalid URL") from exc
    if (
        url.scheme not in ("http", "https")
        or url.host not in ("127.0.0.1", "::1")
        or url.userinfo
        or url.raw_path != b"/"
        or url.fragment
    ):
        raise argparse.ArgumentTypeError(
            "Use a loopback origin such as http://127.0.0.1:8022"
        )
    return str(url)


def journey(
    rng: random.Random, today: date
) -> Generator[tuple[str, str, dict[str, Any]], dict[str, Any], None]:
    start = today + timedelta(days=rng.randint(4, 45))
    dates = {
        "check_in": start.isoformat(),
        "check_out": (start + timedelta(days=rng.randint(1, 5))).isoformat(),
    }
    yield (
        "GET",
        "/api/reservations",
        {"params": {"from": dates["check_in"], "to": dates["check_out"]}},
    )
    available = yield "GET", "/api/rooms/availability", {"params": dates}
    rooms = available["rooms"]
    if rooms and rng.random() < 0.8:
        room = rng.choice(rooms)
        suffix = rng.randrange(100000, 1000000)
        guest = yield (
            "POST",
            "/api/guests",
            {
                "json": {
                    "first_name": "Demo",
                    "last_name": "Traveller",
                    "email": f"lab{suffix}@example.com",
                    "phone": f"7000{suffix}",
                }
            },
        )
        booking = yield (
            "POST",
            "/api/reservations",
            {
                "json": {
                    **dates,
                    "guest_id": guest["id"],
                    "room_id": room["id"],
                }
            },
        )
        path = f"/api/reservations/{booking['id']}"
        if rng.random() < 0.85:
            yield (
                "POST",
                path + "/payments",
                {"headers": {"Idempotency-Key": f"traffic-{booking['id']}"}},
            )
        if rng.random() < 0.3:
            yield "POST", path + "/cancel", {}
        yield "GET", path, {}
    yield "GET", "/api/reports/daily-revenue", {"params": {"date": today.isoformat()}}


def generate(
    client: httpx.Client, count: int, rate: float, seed: int, today: date
) -> int:
    rng = random.Random(seed)
    run = uuid4().hex[:12]
    totals = Counter()
    flow = journey(rng, today)
    step = next(flow)
    due = time.monotonic()
    for i in range(1, count + 1):
        method, path, options = step
        rid = f"traffic-{run}-{i}"
        options.setdefault("headers", {})["X-Request-ID"] = rid
        time.sleep(max(0, due - time.monotonic()))
        due = time.monotonic() + 1 / rate
        try:
            response = client.request(method, path, **options)
            response.raise_for_status()
            if response.headers.get("x-request-id") != rid:
                raise ValueError("Missing request ID")
            totals[response.status_code] += 1
            try:
                step = flow.send(response.json())
            except StopIteration:
                flow = journey(rng, today)
                step = next(flow)
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            reason = (
                f"HTTP {exc.response.status_code}"
                if isinstance(exc, httpx.HTTPStatusError)
                else type(exc).__name__
            )
            print(
                f"Stopped at {i}/{count} {method} {path} {reason} request_id={rid}",
                file=sys.stderr,
            )
            return 1
    print(f"{count} requests, seed={seed}, run={run}, statuses={dict(totals)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", type=local_origin, default="http://127.0.0.1:8022"
    )
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument(
        "--rate", type=float, default=2, help="Maximum requests per second"
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.count < 1 or not math.isfinite(args.rate) or not 0 < args.rate <= 50:
        parser.error("Use count >= 1 and 0 < rate <= 50")
    with httpx.Client(
        base_url=args.base_url, trust_env=False, follow_redirects=False, timeout=20
    ) as client:
        return generate(
            client, args.count, args.rate, args.seed, datetime.now(IST).date()
        )


if __name__ == "__main__":
    raise SystemExit(main())
