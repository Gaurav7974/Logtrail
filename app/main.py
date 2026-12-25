import re
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any
from uuid import uuid4

import pymysql
from fastapi import FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from . import db
from .contracts import Guest, demo
from .logging_setup import log_event, occurrence_var, request_id_var
from .pages import page, router
from .services import billing, guests
from .services import reservations as stays

app = FastAPI(
    title="LogTrail",
    debug=False,
    openapi_url=None if demo() else "/openapi.json",
)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))

HTTP_METHODS = {"GET", "POST", "HEAD", "OPTIONS", "PATCH", "DELETE", "PUT"}
LOGGED_ACTIONS = {"pay", "verify", "cancel", "check-in", "check-out"}
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")
NUMERIC_REQUEST_ID_PATTERN = re.compile(r"[.0-9-]{7,}")


class Booking(BaseModel):
    guest_id: int = Field(gt=0)
    room_id: int = Field(gt=0)
    check_in: date
    check_out: date


class UnhandledError(Exception):
    pass


async def dispatch(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
    method: str,
) -> Response:
    if demo() and method not in ("GET", "HEAD", "OPTIONS"):
        return error(request, 403, "READ_ONLY", "Demo is read only")
    try:
        return await call_next(request)
    except Exception as exc:
        raise UnhandledError from exc


def error(request: Request, status: int, code: str, message: str) -> Response:
    request.state.code = code
    if "text/html" in request.headers.get(
        "accept", ""
    ) and not request.url.path.startswith(("/api/", "/health")):
        response = page(request, "Request unsuccessful", problem=message, code=code)
        response.status_code = status
        return response
    return JSONResponse(
        {
            "error": {"code": code, "message": message},
            "request_id": request_id_var.get(),
        },
        status,
    )


@app.exception_handler(db.Problem)
async def rejected(request: Request, exc: db.Problem) -> Response:
    return error(request, exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError) -> Response:
    return error(
        request, 400, "VALIDATION_ERROR", "Check required fields, dates and identifiers"
    )


@app.exception_handler(HTTPException)
async def missing(request: Request, exc: HTTPException) -> Response:
    return error(request, exc.status_code, "HTTP_ERROR", "Route or method unavailable")


def valid_request_id(value: str) -> bool:
    return bool(REQUEST_ID_PATTERN.fullmatch(value)) and not bool(
        NUMERIC_REQUEST_ID_PATTERN.fullmatch(value)
    )


def request_id_from(headers: Headers) -> str:
    values = headers.getlist("x-request-id")
    rid = values[0] if len(values) == 1 else ""
    return rid if valid_request_id(rid) else uuid4().hex


def route_path(request: Request) -> str:
    route = getattr(request.scope.get("route"), "path", "<unmatched>")
    action = request.path_params.get("action")
    if action in LOGGED_ACTIONS:
        route = route.replace("{action}", action)
    if route == "<unmatched>" and request.url.path.startswith("/api/"):
        return "/api/<unmatched>"
    return route


def logged_ids(request: Request) -> dict[str, int]:
    return {
        key: int(value)
        for key, value in request.path_params.items()
        if key in ("reservation_id", "payment_id")
        and re.fullmatch(r"[0-9]{1,9}", str(value))
    }


@app.middleware("http")
async def trace(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    rid = request_id_from(request.headers)
    token = request_id_var.set(rid)
    occurrence = occurrence_var.set(uuid4().hex)
    method = request.method if request.method in HTTP_METHODS else "OTHER"
    started = perf_counter()
    try:
        log_event("request_start", method=method)
        try:
            response = await dispatch(request, call_next, method)
        except UnhandledError:
            log_event("unhandled_error", "ERROR", error_code="INTERNAL_ERROR")
            response = error(
                request, 500, "INTERNAL_ERROR", "Unexpected application error"
            )
        response.headers["X-Request-ID"] = rid
        status = response.status_code
        log_event(
            "request_end",
            "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO",
            method=method,
            path=route_path(request),
            duration_ms=round((perf_counter() - started) * 1000, 2),
            http_status=status,
            error_code=getattr(request.state, "code", None),
            **logged_ids(request),
        )
        return response
    finally:
        occurrence_var.reset(occurrence)
        request_id_var.reset(token)


@app.get("/health", response_model=None)
def health(request: Request) -> dict[str, Any]:
    try:
        db.rows("SELECT id FROM rooms LIMIT 1")
    except pymysql.MySQLError:
        return error(request, 503, "DATABASE_UNAVAILABLE", "Database unavailable")
    return {"status": "ok", "database": "ok", "mode": "demo" if demo() else "lab"}


@app.get("/api/rooms/availability", response_model=None)
def available(check_in: date, check_out: date) -> dict[str, Any]:
    return stays.availability(check_in, check_out)


@app.post("/api/guests", status_code=201, response_model=None)
def create_guest(guest: Guest) -> dict[str, int]:
    return guests.create_guest(guest.model_dump())


@app.post("/api/reservations", status_code=201, response_model=None)
def reserve(booking: Booking) -> dict[str, Any]:
    return stays.book(**booking.model_dump())


@app.get("/api/reservations", response_model=None)
def search(
    ref: str | None = None,
    phone: str | None = None,
    last_name: str | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    return stays.search_reservations(
        ref=ref,
        phone=phone,
        last_name=last_name,
        start=start,
        end=to,
        page=page,
        page_size=page_size,
    )


@app.get("/api/reservations/{reservation_id}", response_model=None)
def detail(reservation_id: int) -> dict[str, Any]:
    return stays.detail(reservation_id)


@app.post("/api/reservations/{reservation_id}/payments", response_model=None)
def pay(
    reservation_id: int,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    return billing.charge(reservation_id, idempotency_key)


@app.post("/api/payments/{payment_id}/verify", response_model=None)
def verify(payment_id: int) -> dict[str, Any]:
    return billing.verify(payment_id)


@app.post("/api/reservations/{reservation_id}/cancel", response_model=None)
def cancel(reservation_id: int) -> dict[str, Any]:
    return billing.cancel(reservation_id)


@app.post("/api/reservations/{reservation_id}/check-in", response_model=None)
def arrive(reservation_id: int) -> dict[str, Any]:
    return stays.advance(reservation_id, "CHECKED_IN")


@app.post("/api/reservations/{reservation_id}/check-out", response_model=None)
def depart(reservation_id: int) -> dict[str, Any]:
    return stays.advance(reservation_id, "CHECKED_OUT")


@app.get("/api/reports/daily-revenue", response_model=None)
def revenue(date: date) -> dict[str, Any]:
    return stays.revenue(date)


app.include_router(router)
