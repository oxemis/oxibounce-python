"""Test helpers: a client whose HTTP answers are simulated with httpx.MockTransport (no network)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from oxibounce import OxiBounceClient

Answer = httpx.Response | Callable[[httpx.Request], httpx.Response]


class FakeApi:
    """Answers the requests in order and records them (and the waits asked by the library)."""

    def __init__(self, answers: list[Answer]) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert self.answers, f"Unexpected request: {request.method} {request.url}"
        answer = self.answers.pop(0)
        return answer if isinstance(answer, httpx.Response) else answer(request)

    def request(self, index: int = 0) -> httpx.Request:
        assert index < len(self.requests), f"Request #{index} was not sent"
        return self.requests[index]


ClientFactory = Callable[..., tuple[OxiBounceClient, FakeApi]]


@pytest.fixture
def make_client() -> ClientFactory:
    """``make_client([answers], **options)`` → (client, fake API)."""

    def factory(answers: list[Answer], **options: Any) -> tuple[OxiBounceClient, FakeApi]:
        fake = FakeApi(answers)
        client = OxiBounceClient(
            "login", "password", transport=httpx.MockTransport(fake.handle), **options
        )
        client._transport._sleep = fake.sleeps.append
        return client, fake

    return factory


def json_response(
    data: Any, status: int = 200, headers: dict[str, str] | None = None
) -> httpx.Response:
    return httpx.Response(status, json=data, headers=headers)


def error(status: int, message: str) -> httpx.Response:
    """Error answer, as sent by the API: {"Code": ..., "Message": ...}."""
    return json_response({"Code": status, "Message": message}, status)


def raise_error(
    exception: Callable[[httpx.Request], Exception],
) -> Callable[[httpx.Request], httpx.Response]:
    """An answer that raises a network error (built from the request)."""

    def answer(request: httpx.Request) -> httpx.Response:
        raise exception(request)

    return answer


def query(request: httpx.Request) -> dict[str, str]:
    return dict(request.url.params)


def form(request: httpx.Request) -> dict[str, str]:
    return {
        key: values[0]
        for key, values in parse_qs(request.content.decode(), keep_blank_values=True).items()
    }


def done_check(check_id: int, email: str, result: str = "OK", **details: Any) -> dict[str, Any]:
    """A finished check, as returned by GET /check."""
    return {
        "ID": check_id,
        "Email": email,
        "Status": "DONE",
        "Result": result,
        "ResultDetails": {
            "Domain": "example.com",
            "IsDisposable": False,
            "IsFreemail": False,
            "IsFormatValid": True,
            "IsRisky": False,
            "IsRobot": False,
            "IsRole": False,
            "Suggestion": "",
            "Reason": "OK",
            "MailSystem": "",
            **details,
        },
    }
