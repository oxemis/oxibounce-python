from __future__ import annotations

import base64
import platform
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from conftest import ClientFactory, error, json_response, raise_error
from oxibounce import OxiBounceClient, OxiBounceError, __version__


def test_standard_basic_authentication_and_user_agent(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [json_response({"Email": "me@example.com", "Credits": 1})], user_agent="my-app/1.0"
    )
    client.user_api.get_user()

    request = fake.request()
    assert (
        request.headers["Authorization"] == "Basic " + base64.b64encode(b"login:password").decode()
    )
    assert client.auth == base64.b64encode(b"login:password").decode()
    assert request.headers["User-Agent"] == (
        f"oxibounce-python/{__version__} (Python {platform.python_version()}) my-app/1.0"
    )
    assert client.user_agent == request.headers["User-Agent"]
    assert request.headers["Accept"] == "application/json"
    assert str(request.url) == "https://api.oxibounce.com/user"


def test_user_agent_without_suffix(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response({})], user_agent="  ")
    client.user_api.get_user()

    assert fake.request().headers["User-Agent"] == (
        f"oxibounce-python/1.0.0 (Python {platform.python_version()})"
    )


def test_base_url_option(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response({})], base_url="http://localhost:8080/")
    client.user_api.get_user()

    assert client.base_url == "http://localhost:8080"
    assert str(fake.request().url) == "http://localhost:8080/user"


def test_base_url_none_is_the_default(make_client: ClientFactory) -> None:
    client, _ = make_client([], base_url=None)
    assert client.base_url == "https://api.oxibounce.com"


def test_unknown_option_is_rejected() -> None:
    with pytest.raises(TypeError):
        OxiBounceClient("login", "password", timout=3)  # type: ignore[call-arg]


def test_components_share_the_transport(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response({"Email": "me@example.com"}), json_response([])])
    assert client.last_response is None

    client.user_api.get_user()
    client.list_api.get_lists()

    assert len(fake.requests) == 2
    assert client.last_response is not None
    assert client.last_response.request.url.path == "/list"


def test_api_error_becomes_exception_with_details(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [
            json_response(
                {
                    "Code": 400,
                    "Message": "Too many ids to check. Maximum is 100",
                    "DebugDetails": "x",
                },
                400,
            )
        ]
    )

    with pytest.raises(OxiBounceError) as caught:
        client.check_api.get_check_result_async_from_id("1")

    e = caught.value
    assert e.code == 400
    assert e.http_status == 400
    assert e.message == "Too many ids to check. Maximum is 100"
    assert str(e) == "Too many ids to check. Maximum is 100"
    assert e.reason is None, "No Reason sent by the API"
    assert e.details == "x"
    assert "Too many ids" in (e.response_body or "")
    assert not e.is_network_error


def test_error_keys_are_case_insensitive(make_client: ClientFactory) -> None:
    client, _ = make_client([json_response({"code": 402, "message": "Not enough credit"}, 402)])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.start_list(5)

    assert caught.value.code == 402
    assert caught.value.message == "Not enough credit"


def test_non_json_error_becomes_exception(make_client: ClientFactory) -> None:
    client, _ = make_client([httpx.Response(502, text="<html>Bad gateway</html>")])

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    assert caught.value.code == 502
    assert caught.value.message == "HTTP 502 Bad Gateway"
    assert caught.value.response_body == "<html>Bad gateway</html>"


def test_reason_sent_by_the_api_is_kept(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [json_response({"Code": 400, "Message": "Invalid", "Reason": "INVALID_EMAIL"}, 400)]
    )

    with pytest.raises(OxiBounceError) as caught:
        client.check_api.run_check_async("x")

    assert caught.value.reason == "INVALID_EMAIL"


def test_json_string_error_is_the_message(make_client: ClientFactory) -> None:
    client, _ = make_client([json_response("Invalid credentials", 401)])

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    assert caught.value.code == 401
    assert caught.value.message == "Invalid credentials"


def test_network_error_is_wrapped(make_client: ClientFactory) -> None:
    connect = raise_error(lambda request: httpx.ConnectError("Connection refused", request=request))
    client, _ = make_client([connect])

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    e = caught.value
    assert e.code == 0
    assert e.http_status is None
    assert e.response_body is None
    assert e.reason is None
    assert isinstance(e.__cause__, httpx.ConnectError)
    assert e.is_network_error
    assert "Connection refused" in e.message


def test_timeout_is_a_network_error(make_client: ClientFactory) -> None:
    timeout = raise_error(lambda request: httpx.ReadTimeout("timed out", request=request))
    client, _ = make_client([timeout])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.get_lists()

    assert caught.value.is_network_error
    assert isinstance(caught.value.__cause__, httpx.ReadTimeout)


def test_too_many_requests_is_retried_with_retry_after(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(429),
            json_response({"Email": "me@example.com", "Credits": 3}),
        ]
    )

    assert client.user_api.get_user().credits == 3
    assert len(fake.requests) == 3
    # Retry-After: 2, then no header on the 2nd attempt: 2 ** (2 - 1) seconds.
    assert fake.sleeps == [2.0, 2.0]


def test_retry_after_as_http_date(make_client: ClientFactory) -> None:
    past = format_datetime(datetime.now(timezone.utc) - timedelta(minutes=5), usegmt=True)
    far = format_datetime(datetime.now(timezone.utc) + timedelta(hours=2), usegmt=True)
    client, fake = make_client(
        [
            httpx.Response(429, headers={"Retry-After": past}),
            httpx.Response(429, headers={"Retry-After": far}),
            json_response({}),
        ]
    )

    client.user_api.get_user()
    assert fake.sleeps == [0.0, 60.0]


def test_too_many_requests_gives_up_after_max_retries(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(429, headers={"Retry-After": "0"}),
        ],
        max_retries=1,
    )

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    assert caught.value.code == 429
    assert caught.value.reason is None
    assert len(fake.requests) == 2


def test_no_retry_when_max_retries_is_zero(make_client: ClientFactory) -> None:
    client, fake = make_client([httpx.Response(429)], max_retries=0)

    with pytest.raises(OxiBounceError):
        client.user_api.get_user()

    assert len(fake.requests) == 1
    assert fake.sleeps == []


def test_invalid_json_answer(make_client: ClientFactory) -> None:
    client, _ = make_client([httpx.Response(200, text="not json")])

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    assert caught.value.code == OxiBounceError.CODE_LIBRARY
    assert caught.value.reason == OxiBounceError.REASON_INVALID_RESPONSE
    assert caught.value.http_status == 200
    assert caught.value.response_body == "not json"


def test_an_object_was_expected(make_client: ClientFactory) -> None:
    client, _ = make_client([json_response([1, 2])])

    with pytest.raises(OxiBounceError) as caught:
        client.user_api.get_user()

    assert caught.value.code == OxiBounceError.CODE_LIBRARY
    assert caught.value.reason == OxiBounceError.REASON_INVALID_RESPONSE


def test_exception_defaults() -> None:
    e = OxiBounceError("message", 12)
    assert e.code == 12
    assert e.reason is None
    assert e.http_status is None
    assert e.details is None
    assert not e.is_network_error
    assert "message" in repr(e)


def test_http_client_option() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return json_response({"Email": "me@example.com"})

    http_client = httpx.Client(transport=httpx.MockTransport(handle))
    with OxiBounceClient("login", "password", http_client=http_client) as client:
        assert client.user_api.get_user().email == "me@example.com"

    assert requests[0].headers["Authorization"].startswith("Basic ")
    assert not http_client.is_closed, "A client given by the caller is not closed"
    http_client.close()


def test_transport_and_http_client_cannot_be_combined() -> None:
    with pytest.raises(ValueError), httpx.Client() as http_client:
        OxiBounceClient(
            "login",
            "password",
            transport=httpx.MockTransport(lambda r: error(500, "x")),
            http_client=http_client,
        )


def test_context_manager_closes_its_own_client() -> None:
    with OxiBounceClient(
        "login", "password", transport=httpx.MockTransport(lambda r: json_response({}))
    ) as client:
        client.user_api.get_user()

    assert client._transport._http.is_closed
