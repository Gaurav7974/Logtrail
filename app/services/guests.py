from pymysql.cursors import DictCursor

from app import db


def insert_guest(cur: DictCursor, data: dict[str, str]) -> int:
    cur.execute(
        "INSERT INTO guests(first_name,last_name,email,phone) VALUES (%(first_name)s,%(last_name)s,%(email)s,%(phone)s)",
        data,
    )
    return cur.lastrowid


def create_guest(data: dict[str, str]) -> dict[str, int]:
    with db.transaction() as cur:
        return {"id": insert_guest(cur, data)}
