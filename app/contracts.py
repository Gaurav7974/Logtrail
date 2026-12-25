import os

from pydantic import BaseModel, ConfigDict, Field


def demo() -> bool:
    return os.getenv("APP_MODE", "demo") != "lab"


def portfolio() -> bool:
    return os.getenv("APP_MODE") == "portfolio"


class Guest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: str = Field(pattern=r"^[^@ ]+@[^@ ]+\.[^@ ]+$", max_length=200)
    phone: str = Field(pattern=r"^[+0-9 ()-]{5,25}$")
