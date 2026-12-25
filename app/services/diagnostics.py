from datetime import UTC, datetime, timedelta
from typing import Any

from app import db

from .logs import matches, p95, read_events


def endpoints(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups = {}
    for call in calls:
        key = (call.get("method", ""), call["path"])
        group = groups.setdefault(key, {"count": 0, "errors": 0, "slowest": call})
        group["count"] += 1
        group["errors"] += int(call["http_status"] >= 400)
        if call["duration_ms"] > group["slowest"]["duration_ms"]:
            group["slowest"] = call
    return sorted(
        groups.values(), key=lambda item: item["slowest"]["duration_ms"], reverse=True
    )


def identify(events: list[dict[str, Any]]) -> None:
    pending = {}
    for row in events:
        rid = row["request_id"]
        if "occurrence" not in row:
            if row["event"] == "request_start":
                pending[rid] = f"line-{row['line']}"
            row["occurrence"] = pending.setdefault(rid, f"line-{row['line']}")
            if row["event"] == "request_end":
                pending.pop(rid)
        row["key"] = (rid, row["occurrence"])


def _parse_window(since: str, until: str) -> tuple[datetime | None, datetime | None]:
    try:
        first = (
            datetime.strptime(since, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
            if since
            else None
        )
        last = (
            datetime.strptime(until, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
            + timedelta(minutes=1)
            if until
            else None
        )
    except (ValueError, OverflowError) as exc:
        raise db.Problem(400, "INVALID_WINDOW", "Enter a UTC date and time") from exc
    if first and last and first >= last:
        raise db.Problem(400, "INVALID_WINDOW", "Start time must precede end time")
    return first, last


def _within(row: dict[str, Any], first: datetime | None, last: datetime | None) -> bool:
    return (not first or row["timestamp"] >= first) and (
        not last or row["timestamp"] < last
    )


def _in_scope(row: dict[str, Any], rid: str, run: str) -> bool:
    return (not run or row["occurrence"] == run) and (
        not rid or row["request_id"] == rid
    )


def _request_details(
    events: list[dict[str, Any]], rid: str, run: str
) -> tuple[list[dict[str, Any]], bool]:
    if not rid:
        return [], False
    requested = [
        row
        for row in events
        if row["request_id"] == rid and (not run or row["occurrence"] == run)
    ]
    ambiguous = len({row["key"] for row in requested}) > 1
    details = [] if ambiguous else requested
    if details:
        started = details[0]["timestamp"]
        for row in details:
            row["elapsed"] = round((row["timestamp"] - started).total_seconds() * 1000)
    return details, ambiguous


def _visible_keys(
    completed: dict[tuple[str, str], dict[str, Any]],
    section: str,
    *,
    filters: dict[str, Any],
) -> set[tuple[str, str]]:
    visible = set()
    unfiltered = not any(
        filters[field] for field in ("rid", "run", "booking", "payment", "q")
    )
    for key, row in completed.items():
        path = row["path"]
        if section == "activity" and not path.startswith("/api/"):
            continue
        if unfiltered:
            if path == "/health" and not filters["probes"]:
                continue
            if (
                not filters["views"]
                and row.get("method") == "GET"
                and row["http_status"] < 400
                and not path.startswith("/api/")
                and path != "/health"
            ):
                continue
        if filters["method"] and row.get("method") != filters["method"]:
            continue
        if filters["code"] and not str(row["http_status"]).startswith(filters["code"]):
            continue
        visible.add(key)
    return visible


def _log_rows(
    events: list[dict[str, Any]],
    completed: dict[tuple[str, str], dict[str, Any]],
    visible: set[tuple[str, str]],
    *,
    filters: dict[str, Any],
    first: datetime | None,
    last: datetime | None,
) -> list[dict[str, Any]]:
    return [
        row
        for row in reversed(events)
        if _in_scope(row, filters["rid"], filters["run"])
        and _within(row, first, last)
        and (row["key"] in visible or row["key"] not in completed)
        and (not filters["level"] or row["level"] == filters["level"])
        and (not filters["event"] or row["event"] == filters["event"])
        and matches(row, filters["q"])
    ]


def _completed_rows(
    events: list[dict[str, Any]],
    completed: dict[tuple[str, str], dict[str, Any]],
    visible: set[tuple[str, str]],
    *,
    filters: dict[str, Any],
    first: datetime | None,
    last: datetime | None,
) -> list[dict[str, Any]]:
    for selected, field in (
        (filters["booking"], "reservation_id"),
        (filters["payment"], "payment_id"),
    ):
        if selected is not None:
            visible.intersection_update(
                row["key"] for row in events if row.get(field) == selected
            )
    relevant = {
        row["key"]
        for row in events
        if _in_scope(row, filters["rid"], filters["run"]) and matches(row, filters["q"])
    }
    data = [
        row
        for key, row in reversed(completed.items())
        if key in visible and key in relevant and _within(row, first, last)
    ]
    if filters["order"] == "slow":
        data.sort(key=lambda row: row["duration_ms"], reverse=True)
    return data


def select(
    section: str, filters: dict[str, Any], *, payment: int | None, offset: int
) -> dict[str, Any]:
    filters = {**filters, "payment": payment}
    first, last = _parse_window(filters["since"], filters["until"])
    events, note = read_events()
    identify(events)
    completed = {row["key"]: row for row in events if row["event"] == "request_end"}
    details, ambiguous = _request_details(events, filters["rid"], filters["run"])
    visible = _visible_keys(completed, section, filters=filters)
    if section == "logs":
        data = _log_rows(
            events, completed, visible, filters=filters, first=first, last=last
        )
    else:
        data = _completed_rows(
            events, completed, visible, filters=filters, first=first, last=last
        )
    start = (offset - 1) * 30
    times = sorted(row["duration_ms"] for row in data if "duration_ms" in row)
    return {
        "records": data[start : start + 30],
        "more": len(data) > start + 30,
        "count": len(data),
        "types": sorted({row["event"] for row in events}),
        "note": note,
        "details": details,
        "ambiguous": ambiguous,
        "failures": sum(row.get("http_status", 0) >= 400 for row in data),
        "p95": p95(times),
        "avg": round(sum(times) / len(times), 1) if times else None,
        "endpoints": endpoints(data) if section == "activity" else [],
    }
