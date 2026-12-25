# LogTrail

A hotel support console for investigating booking and payment problems. Follow a request from its HTTP response through application logs to the MySQL records and mock gateway ledger.

**[Case study · Two timeouts, one charge](investigations/RCA-001.md)** · [Trace screenshot](docs/trace.png) · [Payment history](docs/payment-history.png) · [Mobile](docs/mobile.png)

![LogTrail overview with booking activity, length of stay and a front desk queue](docs/overview.png)

## A payment returned 504. Was the guest charged?

In a controlled simulation, the gateway recorded ₹4,032 but the application received no confirmation. A retry returned another 504. The operator verified the original payment and confirmed the reservation without charging again.

1. Find `case-charge` in [the recorded requests](app/portfolio.jsonl). The application marked payment 50001 as `UNKNOWN`.
2. Compare `case-replay` with `case-verify`. The retry reused the payment. Verification looked up the existing settlement.
3. Inspect [the reconciliation logic](app/services/billing.py) and [the reproduction script](scripts/portfolio_case.py). The script checks the ledger before and after verification.

![Request timeline showing the timeout and the payment state](docs/trace.png)

## How it works

FastAPI serves JSON endpoints and Jinja pages. Vanilla JavaScript handles charts, search and local investigation drafts. MySQL stores bookings, payments and refunds. The simulated gateway commits separately so a response can fail after settlement.

- **Reservations** use room locks and overlap checks to prevent concurrent double bookings.
- **Payments** use idempotency keys to distinguish retries from new attempts.
- **Diagnostics** group structured events by request ID and occurrence. Activity views show response times and errors. Operators can bookmark evidence and export Markdown notes.
- **Data** includes 300 rooms, 5,000 synthetic guests and 50,000 seeded stays. Financial reports use Indian Standard Time and logs use UTC.

## Run the local lab

Install Docker Compose and Python. From the repository root, run the following once on a fresh database.

```sh
python scripts/setup.py
docker compose up --build -d --wait
docker compose exec app python -m db.seed
docker compose exec app python -m db.validate
```

Open the [console](http://127.0.0.1:8022), [API docs](http://127.0.0.1:8022/docs) or [health check](http://127.0.0.1:8022/health). On later starts use `docker compose up -d --wait`. Run `docker compose exec app python -m pytest -q` against the isolated test database.

The local lab allows writes and shows its own logs. The [Railway portfolio configuration](DEPLOYMENT.md) uses a dedicated database and the recorded case. It rejects writes and keeps live visitor logs out of the UI. Neither mode provides user accounts or built-in public rate limiting.

## Documentation

[Setup](SETUP.md) · [Console guide](docs/workstation.md) · [Architecture](docs/CODEBASE_MAP.md) · [API checks](docs/api-testing.md) · [Postman](postman/README.md) · [Logging](docs/logging.md) · [Verification](docs/verification.md)

All records and payment activity are synthetic. This is an AI-assisted portfolio project. The investigation documents a local simulation, with no real customers or payment provider involved.

[MIT license](LICENSE)
