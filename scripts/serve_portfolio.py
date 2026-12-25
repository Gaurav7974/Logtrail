"""Start the read-only portfolio service on Railway or in local Docker."""

import os

import uvicorn

from app.db import rows


def main() -> None:
    os.environ.update(APP_MODE="portfolio", LOG_TARGET="stdout")
    if not rows(
        """SELECT p.id FROM payments p JOIN reservations r ON r.id=p.reservation_id
        WHERE p.id=50001 AND r.id=50001 AND p.idempotency_key='case-001'
        AND p.status='SUCCESS' AND r.status='CONFIRMED'"""
    ):
        raise SystemExit(
            "Missing portfolio case. Run the initialization job in railway-init.toml first."
        )
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        access_log=False,
    )


if __name__ == "__main__":
    main()
