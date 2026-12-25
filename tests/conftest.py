import pytest

from app.logging_setup import configure_logging


@pytest.fixture(autouse=True)
def isolated_log(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_NAME", "harbor_test")
    monkeypatch.setenv("LOG_TARGET", "file")
    monkeypatch.setenv("LOG_FILE", str(tmp_path / "test.log"))
    configure_logging()
