# Codebase map: LogTrail

A synthetic hotel-booking support console used to practise API and log diagnostics.
FastAPI serves a small JSON API and server-rendered operator pages. MySQL stores
bookings, payments, refunds and a mock gateway ledger. Structured JSON logs are
written to `logs/app.log` (or stdout) and are read back by the diagnostics pages.

`APP_MODE=lab` enables every screen. `APP_MODE=demo` is read-only: writes return 403
and the diagnostics/payment pages return 404 (`app/main.py:55`, `app/pages.py:195`).

`APP_MODE=portfolio` enables the read-only diagnostic screens using a fixed
recording from `app/portfolio.jsonl`. [Deployment](../DEPLOYMENT.md) describes the
separate reader account, database provisioning and startup checks.

## Entry points

- `app/main.py:25` - `app = FastAPI(...)`, the ASGI application. Started with
  `uvicorn app.main:app` (`Dockerfile:11`). The HTML router is added at `app/main.py:246`.
- `app/pages.py:18` - `router` for all HTML pages; `page()` at `app/pages.py:27` renders
  `templates/desk.html`.
- `db/init.py:6` - `install()` applies `db/schema.sql`; runs at container start.
- `db/seed.py:10` - `seed()` fills the lab database with 50,000 stays; refuses a non-empty database.
- `db/validate.py:10` - `validate()` checks the seeded data; `check()` at line 5 raises
  `SystemExit` on a mismatch.
- `scripts/traffic.py:130` - `main()` sends realistic HTTP traffic to a running app.
- `scripts/setup.py` - creates `.env` with random passwords and the `logs/` folder.
- `scripts/run_postman.py` - runs the Postman collection in three gateway modes using Docker.

## Folders and modules

- `app/` - the web application.
  - `main.py` - app setup, request-id middleware, exception handlers, JSON API routes.
  - `pages.py` - HTML page routes and Jinja environment.
  - `db.py` - MySQL connection, `transaction()` context manager, `Problem` error, query helpers.
  - `contracts.py` - `Guest` pydantic model and the `demo()` mode switch.
  - `gateway.py` - mock payment gateway; writes its own `gateway_transactions` ledger.
  - `logging_setup.py` - JSON log format, handler setup, request-id/occurrence context variables.
  - `__init__.py` - loads `.env` when the package is imported (`app/__init__.py:5`).
  - `services/reservations.py` - rooms/availability, booking, search, detail, check-in/out, revenue.
  - `services/billing.py` - payment charge/verify, cancellation and refunds.
  - `services/guests.py` - guest insert and create.
  - `services/console.py` - dashboard, report, payment and inventory SQL queries, paging helper.
  - `services/logs.py` - reads `logs/app.log`, searches events, p95 and the API pulse summary.
  - `services/diagnostics.py` - filtering and grouping for the log, activity and trace pages.
  - `templates/` - `desk.html` is the layout; each screen is an include. `ui.html` holds macros.
  - `static/` - `desk.css` (all styling), `desk.js` (all browser behavior), `sail.svg` (favicon).
- `db/` - `schema.sql` (tables), `bootstrap.sql` (creates `harbor_test` for pytest),
  `init.py`, `seed.py`, `validate.py`.
- `scripts/` - `setup.py`, `traffic.py`, `run_postman.py`, `portfolio_case.py` and `serve_portfolio.py`.
- `tests/` - pytest suites: `test_workflows.py` (booking/payment/cancel),
  `test_panel_workflows.py` (operator pages), `test_console.py`, `test_logging.py`,
  `test_diagnostics.py`, `test_seed.py`, `test_validate.py`, `test_traffic.py` and `test_portfolio.py`.
- `postman/` - collection and environment for API checks.
- `docs/`, `investigations/`, `logs/` - documentation, a worked case and practice worksheets, runtime logs.

## Data model (`db/schema.sql`, all InnoDB)

- `rooms` - id, room_number (unique), room_type, nightly_rate.
- `guests` - id, first_name, last_name, email, phone, created_at.
- `reservations` - id, booking_ref (unique), guest_id -> guests, room_id -> rooms,
  check_in, check_out, nightly_rate, total_amount, status
  (PENDING/CONFIRMED/CHECKED_IN/CHECKED_OUT/CANCELLED), created_at, updated_at, cancelled_at.
- `payments` - id, reservation_id -> reservations, amount, status
  (PENDING/SUCCESS/FAILED/UNKNOWN/VOID_DUPLICATE), idempotency_key, gateway_txn_id,
  created_at, paid_at.
- `refunds` - id, reservation_id, payment_id -> payments, amount, status
  (PENDING/SUCCESS/FAILED), reason, gateway_refund_id, created_at, processed_at.
- `gateway_transactions` - id, gateway_ref (unique), idempotency_key,
  type (CHARGE/REFUND), amount, status (SUCCESS/DECLINED), created_at. This is the
  mock gateway's independent record, like an external settlement report.

`SPEC.md` also lists ticket tables, but they belong to the later project and do not
exist in this codebase.

## One request, start to finish: pay a booking

`POST /api/reservations/{id}/payments` with an `Idempotency-Key` header.

1. `app/main.py:214` `pay()` reads the header and calls `billing.charge`.
2. The middleware `app/main.py:128` wraps every request: it picks or generates
   `X-Request-ID` (`main.py:131`, helper at `main.py:102`), logs `request_start`
   (`main.py:137`), sends the response and logs `request_end` with status, duration and
   route (`main.py:145-156`).
3. `app/services/billing.py:51` `charge()` rejects a missing/invalid key, then
   `_start_charge` (`billing.py:25`) opens a transaction, takes a MySQL named lock,
   locks the reservation row via `find` (`reservations.py:138`), and reuses the
   payment for that key or inserts a PENDING one (`billing.py:33-49`).
4. `billing.py:59` calls `gateway.charge` (`gateway.py:45`), which uses `_settle`
   (`gateway.py:10`): optional delay, lock, then return an existing or insert a new
   gateway transaction in its own committed transaction.
5. `billing.py:69` `finalize()` maps the gateway result to SUCCESS/FAILED/UNKNOWN
   (`payment_state`, `billing.py:63`), locks booking and payment, confirms the booking
   on success and updates the payment.
6. `billing.py:13` `outcome()` returns payment + reservation, or raises `Problem`
   (409/504) which `main.py:79` turns into the JSON error shape (`error()`, `main.py:62`).
7. Log lines come from `logging_setup.log_event`; the diagnostics pages read them
   through `services/logs.py:44` (`read_events`) and `services/diagnostics.py:173` (`select`).

See [local verification](verification.md) for test results.
