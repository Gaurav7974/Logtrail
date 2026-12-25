from pathlib import Path

from app.db import transaction


def install() -> None:
    with transaction() as cur:
        for sql in Path(__file__).with_name("schema.sql").read_text().split(";"):
            if sql.strip():
                cur.execute(sql)


if __name__ == "__main__":
    install()
