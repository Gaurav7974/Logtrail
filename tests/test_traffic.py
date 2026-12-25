from argparse import ArgumentTypeError
from datetime import date

import httpx
import pytest

from scripts.traffic import generate, local_origin


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://127.0.0.1@example.com",
        "http://127.0.0.1/other",
        "file:///etc",
        "http://localhost",
        "http://user:pass@127.0.0.1",
    ],
)
def test_reject_nonlocal_or_ambiguous_origin(url):
    with pytest.raises(ArgumentTypeError):
        local_origin(url)


def test_redirect_stops_traffic(capsys):
    calls = []

    def redirect(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://example.com"})

    with httpx.Client(
        transport=httpx.MockTransport(redirect), base_url="http://127.0.0.1"
    ) as client:
        assert generate(client, 5, 50, 42, date(2027, 1, 1)) == 1
    assert len(calls) == 1
    assert calls[0].headers["x-request-id"] in capsys.readouterr().err


def test_exact_budget_and_seed(monkeypatch):
    monkeypatch.setattr("scripts.traffic.time.sleep", lambda seconds: None)
    calls = []

    def respond(request):
        calls.append((request.method, request.url, request.content))
        return httpx.Response(
            200,
            json={"rooms": [{"id": 1}], "id": 1},
            headers={"X-Request-ID": request.headers["X-Request-ID"]},
        )

    with httpx.Client(
        transport=httpx.MockTransport(respond), base_url="http://127.0.0.1"
    ) as client:
        for _ in range(2):
            assert generate(client, 30, 10, 42, date(2027, 1, 1)) == 0
    assert len(calls) == 60
    assert calls[:30] == calls[30:]
