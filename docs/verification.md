# Local verification · 25 December 2026

The writable lab and the portfolio preview used separate MySQL instances. The portfolio preview ran in Docker on a non-default port. The database account had SELECT access only.

| Check | Local result |
|---|---|
| `python -m pytest -q` | 46 passed. Starlette emitted one TestClient deprecation warning. |
| `ruff check . --ignore-noqa` and `ruff format --check .` | Passed |
| `python -m db.validate` | 50,000 seed stays, 49,093 payment attempts and 2,464 refunds validated before case creation |
| `python -m scripts.portfolio_case` | HTTP 201, 504, 504, 200 and 200. One settled charge for ₹4,032. |
| Portfolio browser check | Chromium at 1440 and 390 pixels. All 12 routes loaded at both widths with no horizontal document overflow, JavaScript exceptions or POST forms. |
| Public restrictions | POST to reservations and payment verification returned 403. API docs and the OpenAPI schema returned 404. |

Browser coverage included the overview, reservation list and detail, payment list, booking payment history, settlement detail, daily revenue, activity, logs, trace list, a single trace and investigations. This was a local smoke check. GitHub Actions and a live Railway deployment have not been verified.

[Case report](../investigations/RCA-001.md) · [Deployment steps](../DEPLOYMENT.md)
