import json
import logging
import os
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "harbor"
request_id_var = ContextVar("trace", default=None)
occurrence_var = ContextVar("occurrence", default=None)
logger = logging.getLogger(LOGGER_NAME)
fields = {
    "reservation_id",
    "payment_id",
    "method",
    "path",
    "http_status",
    "error_code",
    "duration_ms",
    "refund_id",
}


def configure_logging() -> None:
    target = os.getenv("LOG_TARGET", "stdout")
    if target not in ("file", "stdout", "both"):
        raise ValueError("Invalid LOG_TARGET")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()
    if target != "file":
        logger.addHandler(logging.StreamHandler(sys.stdout))
    if target != "stdout":
        path = Path(os.getenv("LOG_FILE", "logs/app.log"))
        path.parent.mkdir(exist_ok=True, parents=True)
        logger.addHandler(
            RotatingFileHandler(
                path, maxBytes=5_000_000, backupCount=2, encoding="utf8"
            )
        )


def log_event(
    event: str,
    level: str = "INFO",
    message: str | None = None,
    **values: object,
) -> None:
    if not logger.handlers:
        configure_logging()
    row = {k: v for k, v in values.items() if k in fields and v is not None}
    if occurrence_var.get():
        row["occurrence"] = occurrence_var.get()
    row.update(
        ts=datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        event=event,
        level=level,
        request_id=request_id_var.get(),
        message=message or event.replace("_", " ").capitalize(),
    )
    logger.log(getattr(logging, level), json.dumps(row, separators=(",", ":")))
