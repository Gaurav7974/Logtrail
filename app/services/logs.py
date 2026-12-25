import json
import os
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.contracts import portfolio

EVENT_FIELDS = ("ts", "event", "level", "request_id")
SEARCH_FIELDS = (
    "request_id",
    "event",
    "path",
    "reservation_id",
    "payment_id",
    "message",
    "error_code",
    "method",
    "http_status",
)


def p95(values: Iterable[float | int]) -> float | int | None:
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[(95 * len(ordered) - 1) // 100]


def _valid_event(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    if not all(isinstance(entry.get(field), str) for field in EVENT_FIELDS):
        return False
    if entry["event"] != "request_end":
        return True
    return (
        isinstance(entry.get("http_status"), int)
        and isinstance(entry.get("duration_ms"), (float, int))
        and isinstance(entry.get("path"), str)
    )


def read_events() -> tuple[list[dict[str, Any]], str]:
    if portfolio():
        path = Path(__file__).resolve().parents[1] / "portfolio.jsonl"
    else:
        path = Path(os.getenv("LOG_FILE", "logs/app.log"))
        if os.getenv("LOG_TARGET") == "stdout" or not path.is_file():
            return [], "File logging is unavailable. Select file or both in LOG_TARGET."
    with path.open(encoding="utf8", errors="replace") as source:
        lines = deque(enumerate(source, 1), maxlen=10000)
    events = []
    skipped = 0
    for line, text in lines:
        try:
            entry = json.loads(text)
            if not _valid_event(entry):
                skipped += 1
                continue
            entry["timestamp"] = datetime.fromisoformat(entry["ts"]).astimezone(UTC)
            entry["line"] = line
            events.append(entry)
        except (ValueError, TypeError):
            skipped += 1
    if portfolio():
        return events, "Recorded synthetic requests · UTC"
    return (
        events,
        f"Latest {len(lines):,} file lines · {skipped} unreadable or outside requests · UTC",
    )


def matches(row: dict[str, Any], q: str) -> bool:
    return any(
        q.casefold() in str(row.get(key, "")).casefold() for key in SEARCH_FIELDS
    )


def api_pulse() -> dict[str, Any] | None:
    events, _ = read_events()
    calls = [
        row
        for row in events
        if row["event"] == "request_end" and row["path"].startswith("/api/")
    ]
    if not calls:
        return None
    return {
        "count": len(calls),
        "client": sum(400 <= row["http_status"] < 500 for row in calls),
        "server": sum(row["http_status"] >= 500 for row in calls),
        "last": calls[-1],
        "p95": p95(row["duration_ms"] for row in calls),
    }
