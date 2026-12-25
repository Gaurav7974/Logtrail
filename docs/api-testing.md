# API checks

Use [the local OpenAPI explorer](http://127.0.0.1:8022/docs) for parameter names and [the collection](../postman/README.md) for executable examples.

| Request | Expected result |
|---|---|
| GET /health | 200 when database is reachable, 503 on failure |
| GET /api/rooms/availability | check_in and check_out as YYYY-MM-DD, list with tax-inclusive totals |
| POST /api/guests | 201 and guest ID |
| POST /api/reservations | 201 and pending stay, 409 for overlap |
| GET /api/reservations | ref, phone, last_name, from, to, page and page_size filters |
| GET /api/reservations/{id} | Stay and payment/refund summaries |
| POST /api/reservations/{id}/payments | Idempotency-Key required, 200 on success |
| POST /api/payments/{id}/verify | Recheck settlement |
| POST /api/reservations/{id}/cancel | Cancel once, then 409 |
| POST /api/reservations/{id}/check-in or check-out | Enforce valid progression |
| GET /api/reports/daily-revenue | date selects an IST calendar day |

A rejected request carries error.code, error.message and request_id. Check both status and body. Validation returns 400 and missing resources return 404. Request IDs correlate individual attempts. An idempotency key identifies the payment intent.

Use `docker compose exec app python -m pytest -q tests/test_workflows.py` for real MySQL checks. Two clients cross a barrier and compete for the same resource. The tests also check the number of settlement records and the amount refunded.
