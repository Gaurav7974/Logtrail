from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from . import db
from .contracts import Guest, demo, portfolio
from .logging_setup import request_id_var
from .services import billing, console, logs
from .services import diagnostics as traces
from .services import reservations as stays

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
DIAGNOSTIC_TITLES = {
    "logs": "Log explorer",
    "activity": "API activity",
    "traces": "Request traces",
}


def page(request: Request, title: str, **values) -> Response:
    active = request.url.path.split("/")[1] or "overview"

    def change(**params):
        return request.url.include_query_params(**params).query

    context = {
        "title": title,
        "active": active,
        "change": change,
        "offset": values.pop("page_number", 1),
        "trace": request_id_var.get(),
        "demo": demo(),
        "portfolio": portfolio(),
        "diagnostics_enabled": not demo() or portfolio(),
        **values,
    }
    return templates.TemplateResponse(request, "desk.html", context)


@router.get("/")
def overview(request: Request, days: int = 14, queue: str = "recent") -> Response:
    queues = {
        "recent": ("", None, "arrival"),
        "arrivals": ("CONFIRMED", stays.today(), "arrival"),
        "departures": ("CHECKED_IN", stays.today(), "departure"),
        "pending": ("PENDING", None, "arrival"),
    }
    if queue not in queues:
        queue = "recent"
    status, day, period = queues[queue]
    result = console.inventory("", status, day, day, period, "", 1)
    filters = f"status={status}&period={period}"
    if day:
        filters += f"&start={day}&end={day}"
    return page(
        request,
        "Operations overview",
        records=result["records"][:6],
        queue=queue,
        filters=filters,
        pulse=logs.api_pulse() if not demo() or portfolio() else None,
        **console.overview(days if days in (7, 14, 30) else 14),
    )


@router.get("/reservations")
def index(
    request: Request,
    q: str = "",
    ref: str = "",
    last_name: str = "",
    status: str = "",
    start: str = "",
    end: str = "",
    period: str = "arrival",
    nights: str = "",
    offset: Annotated[int, Query(ge=1, le=1000000)] = 1,
) -> Response:
    try:
        first = date.fromisoformat(start) if start else None
        last = date.fromisoformat(end) if end else None
    except ValueError as exc:
        raise db.Problem(400, "INVALID_DATE", "Check the date range") from exc
    q = (q or ref or last_name).strip()
    return page(
        request,
        "Reservations",
        q=q,
        status=status,
        start=start,
        end=end,
        period=period,
        nights=nights,
        page_number=offset,
        **console.inventory(q, status, first, last, period, nights, offset),
    )


@router.get("/reservations/new")
def new(
    request: Request, check_in: date | None = None, check_out: date | None = None
) -> Response:
    start = check_in or stays.today() + timedelta(days=7)
    if start.year >= 9999:
        raise db.Problem(400, "INVALID_DATE", "Choose an earlier arrival")
    end = check_out or start + timedelta(days=2)
    return page(
        request, "New booking", start=start, end=end, **stays.availability(start, end)
    )


@router.post("/reservations/new")
def create(
    first_name: Annotated[str, Form()],
    last_name: Annotated[str, Form()],
    email: Annotated[str, Form()],
    phone: Annotated[str, Form()],
    room_id: Annotated[int, Form()],
    check_in: Annotated[date, Form()],
    check_out: Annotated[date, Form()],
) -> RedirectResponse:
    stays.dates(check_in, check_out)
    try:
        guest = Guest(
            first_name=first_name, last_name=last_name, email=email, phone=phone
        )
    except ValidationError as exc:
        raise db.Problem(400, "VALIDATION_ERROR", "Check guest details") from exc
    booking = stays.book(
        None, room_id, check_in, check_out, new_guest=guest.model_dump()
    )
    return booking_redirect(booking["id"])


def booking_redirect(rid: int) -> RedirectResponse:
    return RedirectResponse(
        f"/reservations/{rid}?action_id={request_id_var.get()}", 303
    )


@router.get("/reservations/{reservation_id}")
def show(request: Request, reservation_id: int, action_id: str = "") -> Response:
    booking = stays.detail(reservation_id)
    return page(
        request,
        booking["booking_ref"],
        b=booking,
        action_id=action_id,
        estimate=billing.refundable(
            booking["check_in"],
            datetime.now(UTC),
            sum(p["amount"] for p in booking["payments"] if p["status"] == "SUCCESS"),
            booking["nightly_rate"],
        ),
        key=uuid4().hex,
        waiting=[
            p for p in booking["payments"] if p["status"] in ("PENDING", "UNKNOWN")
        ],
    )


@router.post("/reservations/{reservation_id}/{action}")
def update(
    reservation_id: int,
    action: str,
    key: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if action == "pay":
        billing.charge(reservation_id, key)
    elif action == "verify":
        billing.verify_reservation(reservation_id)
    elif action == "cancel":
        billing.cancel(reservation_id)
    elif action in ("check-in", "check-out"):
        stays.advance(
            reservation_id, "CHECKED_IN" if action == "check-in" else "CHECKED_OUT"
        )
    else:
        raise db.Problem(404, "NOT_FOUND", "Unknown action")
    return booking_redirect(reservation_id)


@router.get("/reports/daily-revenue")
def report(request: Request, date: date | None = None) -> Response:
    day = date or stays.today()
    totals = stays.revenue(day, with_entries=True)
    return page(request, "Daily revenue", report=totals, entries=totals["entries"])


def require_diagnostics() -> None:
    if demo() and not portfolio():
        raise db.Problem(404, "NOT_FOUND", "This page is unavailable in this demo")


private = APIRouter(
    dependencies=[Depends(require_diagnostics)], include_in_schema=False
)


@private.get("/payments")
def payment_list(
    request: Request,
    q: str = "",
    status: str = "",
    rid: int | None = None,
    days: Annotated[int, Query(ge=0, le=30)] = 0,
    offset: Annotated[int, Query(ge=1, le=1000000)] = 1,
) -> Response:
    selected = stays.detail(rid) if rid is not None else None
    return page(
        request,
        "Payment history" if selected else "Payments",
        selected=selected,
        q=q,
        status=status,
        rid=rid,
        days=days,
        page_number=offset,
        **console.payments(q.strip(), status, offset, rid, days),
    )


@private.get("/payments/{pid}")
def payment_detail(request: Request, pid: int) -> Response:
    return page(request, f"Payment #{pid}", **console.settlement(pid))


@private.get("/activity")
@private.get("/logs")
@private.get("/traces")
def diagnostics(
    request: Request,
    q: str = "",
    level: str = "",
    method: str = "",
    code: str = "",
    event: str = "",
    rid: str = "",
    probes: bool = False,
    views: bool = False,
    run: str = "",
    order: str = "",
    since: str = "",
    until: str = "",
    booking: int | None = None,
    payment: int | None = None,
    offset: Annotated[int, Query(ge=1, le=1000000)] = 1,
) -> Response:
    section = request.url.path[1:]
    filters = {
        "q": q.strip(),
        "level": level,
        "method": method,
        "code": code,
        "event": event,
        "rid": rid,
        "probes": probes,
        "views": views,
        "run": run,
        "order": order,
        "since": since,
        "until": until,
        "booking": booking,
    }
    selection = traces.select(section, filters, payment=payment, offset=offset)
    return page(
        request,
        DIAGNOSTIC_TITLES[section],
        **filters,
        payment_id=payment,
        page_number=offset,
        **selection,
    )


@private.get("/investigations")
def investigations(request: Request, case: str = "RCA-001") -> Response:
    if case not in ("RCA-001", "RCA-002", "RCA-003"):
        raise db.Problem(404, "NOT_FOUND", "No such worksheet")
    return page(request, "Investigations", case=case)


router.include_router(private)
