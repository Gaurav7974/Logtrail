import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from hashlib import sha256
from typing import Any

import pymysql
from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from .logging_setup import log_event


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


def connect() -> Connection:
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        user=os.getenv("DB_USER", "desk"),
        password=os.environ["DB_PASSWORD"],
        database=os.getenv("DB_NAME", "harbor"),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=4,
        read_timeout=30,
        init_command="SET SESSION time_zone='+00:00', transaction_isolation='READ-COMMITTED'",
    )


@contextmanager
def transaction(**ids: int) -> Iterator[DictCursor]:
    connection = connect()
    try:
        with connection.cursor() as cur:
            yield cur
        connection.commit()
    except Exception as exc:
        connection.rollback()
        log_event(
            "transaction_rollback",
            "WARNING",
            error_code=getattr(exc, "code", "STORAGE_ERROR"),
            **ids,
        )
        raise
    finally:
        connection.close()


def one(
    cur: DictCursor, query: str, args: Sequence[object] = ()
) -> dict[str, Any] | None:
    cur.execute(query, args)
    return cur.fetchone()


def lock_key(cur: DictCursor, key: str) -> None:
    name = sha256(key.encode()).hexdigest()
    if one(cur, "SELECT GET_LOCK(%s,5) AS acquired", (name,))["acquired"] != 1:
        raise Problem(409, "BUSY", "Request already in progress")


def rows(query: str, args: Sequence[object] = ()) -> list[dict[str, Any]]:
    connection = connect()
    try:
        with connection.cursor() as cur:
            cur.execute(query, args)
            return list(cur.fetchall())
    finally:
        connection.close()
