from __future__ import annotations

import httpx
import pytest

from conftest import ClientFactory, done_check, error, form, json_response, query, raise_error
from oxibounce import MAX_POLL_FAILURES, EmailCheck, EmailCheckResult, OxiBounceError


def test_run_check_async_sends_addresses_in_the_body(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(
                [{"ID": 11, "Email": "a@example.com"}, {"ID": 12, "Email": "b@example.com"}]
            )
        ]
    )
    checks = client.check_api.run_check_async("a@example.com; b@example.com;")

    request = fake.request()
    assert request.method == "POST"
    assert request.url.path == "/check"
    assert request.url.query == b"", "No address in the URL"
    assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert form(request) == {"email": "a@example.com;b@example.com"}

    assert len(checks) == 2
    assert isinstance(checks[0], EmailCheck)
    assert checks[0].id == 11
    assert checks[0].email == "a@example.com"
    assert checks[0].status == EmailCheck.STATUS_PENDING
    assert checks[0].is_pending


def test_run_check_async_advanced_and_iterable(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response([{"ID": 11, "Email": "a@example.com"}])])
    client.check_api.run_check_async(["a@example.com", " b@example.com;c@example.com", ""], True)

    assert form(fake.request()) == {
        "email": "a@example.com;b@example.com;c@example.com",
        "adv": "1",
    }


def test_run_check_async_empty_array_is_an_answer(make_client: ClientFactory) -> None:
    client, _ = make_client([json_response([])])
    assert client.check_api.run_check_async("a@example.com") == []


def test_get_check_result_maps_every_field(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(
                [
                    done_check(
                        11,
                        "a@example.com",
                        "NOTSURE",
                        Domain="example.com",
                        IsRole=True,
                        IsFreemail=True,
                        IsDisposable=True,
                        IsRisky=True,
                        IsRobot=True,
                        IsFormatValid=True,
                        Reason="ACCEPT_ALL",
                        MailSystem="Microsoft",
                        Suggestion="a@example.org",
                    ),
                    {"ID": 12, "Email": "b@example.com", "Status": "PENDING"},
                ]
            )
        ]
    )

    results = client.check_api.get_check_result_async_from_id("11;12")
    assert fake.request().method == "GET"
    assert query(fake.request()) == {"id": "11;12"}

    a = results["a@example.com"]
    assert a.is_done
    assert a.id == 11
    assert a.result == EmailCheckResult.RESULT_NOTSURE == "NOTSURE"
    assert a.reason == EmailCheckResult.REASON_ACCEPT_ALL
    assert a.is_role
    assert a.is_freemail
    assert a.is_disposable
    assert a.is_risky
    assert a.is_robot
    assert a.is_format_valid
    assert a.domain == "example.com"
    assert a.mail_system == "Microsoft"
    assert a.suggestion == "a@example.org"

    # A pending check: every field has its default value.
    b = results["b@example.com"]
    assert b.is_pending
    assert b.result == ""
    assert b.reason == ""
    assert b.is_role is False


def test_partial_or_null_details_do_not_fail(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [
            json_response(
                [
                    {
                        "ID": 1,
                        "Email": "a@example.com",
                        "Status": "DONE",
                        "Result": "KO",
                        "ResultDetails": {"Reason": "ERR_INVALID_FORMAT", "Suggestion": None},
                    },
                    {
                        "ID": 2,
                        "Email": "b@example.com",
                        "Status": "DONE",
                        "Result": None,
                        "ResultDetails": None,
                    },
                ]
            )
        ]
    )

    results = client.check_api.get_check_result_async_from_id("1;2")
    assert results["a@example.com"].reason == "ERR_INVALID_FORMAT"
    assert results["a@example.com"].domain == ""
    assert results["a@example.com"].suggestion == ""
    assert results["b@example.com"].result == ""


def test_yes_no_booleans_are_understood(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [json_response([done_check(1, "a@example.com", "OK", IsRole="Yes", IsFreemail="No")])]
    )
    result = client.check_api.get_check_result_async_from_id(1)["a@example.com"]

    assert result.is_role is True
    assert result.is_freemail is False


def test_more_than_100_ids_are_split(make_client: ClientFactory) -> None:
    ids = list(range(1, 251))
    answers = [
        json_response([done_check(i, f"user{i}@example.com") for i in ids[start : start + 100]])
        for start in range(0, 250, 100)
    ]
    client, fake = make_client(answers)

    results = client.check_api.get_check_result_async(ids)

    assert len(fake.requests) == 3
    assert [len(query(r)["id"].split(";")) for r in fake.requests] == [100, 100, 50]
    assert len(results) == 250


def test_duplicate_ids_are_sent_once(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response([done_check(5, "a@example.com")])])
    client.check_api.get_check_result_async_from_id("5;5; 6;")

    assert query(fake.request()) == {"id": "5;6"}


def test_no_id_lets_the_api_answer(make_client: ClientFactory) -> None:
    client, fake = make_client([error(400, "Missing parameter : id")])

    with pytest.raises(OxiBounceError) as caught:
        client.check_api.get_check_result_async_from_id("")

    assert caught.value.code == 400
    assert query(fake.request()) == {"id": ""}


def test_not_found_batch_is_skipped_when_others_have_results(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [
            json_response([done_check(i, f"user{i}@example.com") for i in range(1, 101)]),
            error(404, "Can't find the requested tests ids"),
        ]
    )

    results = client.check_api.get_check_result_async_from_id(
        ";".join(str(i) for i in range(1, 102))
    )
    assert len(results) == 100


def test_not_found_everywhere_gives_an_empty_dict(make_client: ClientFactory) -> None:
    client, _ = make_client([error(404, "Can't find the requested tests ids")])

    assert client.check_api.get_check_result_async_from_id("999") == {}


def test_other_errors_are_not_swallowed(make_client: ClientFactory) -> None:
    client, fake = make_client([error(500, "Internal error")])

    with pytest.raises(OxiBounceError) as caught:
        client.check_api.get_check_result_async_from_id(";".join(str(i) for i in range(1, 102)))

    assert caught.value.code == 500
    assert len(fake.requests) == 1


def test_get_check_result_async_from_email_checks(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response([{"ID": 5, "Email": "a@example.com"}]),
            json_response([done_check(5, "a@example.com")]),
        ]
    )
    checks = client.check_api.run_check_async("a@example.com")
    results = client.check_api.get_check_result_async(checks)

    assert query(fake.request(1)) == {"id": "5"}
    assert results["a@example.com"].result == EmailCheckResult.RESULT_OK


def test_check_emails_polls_until_done(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response([{"ID": 1, "Email": "a@example.com"}]),
            json_response([{"ID": 1, "Email": "a@example.com", "Status": "PENDING"}]),
            json_response([done_check(1, "a@example.com", "KO", Reason="ERR_DOESNOTEXIST")]),
        ]
    )

    results = client.check_api.check_emails("a@example.com", 0, True)

    assert form(fake.request(0)) == {"email": "a@example.com", "adv": "1"}
    assert fake.sleeps == [1.0, 1.0]
    assert results["a@example.com"].result == EmailCheckResult.RESULT_KO
    assert results["a@example.com"].reason == EmailCheckResult.REASON_DOES_NOT_EXIST


def test_check_emails_stops_at_timeout(make_client: ClientFactory) -> None:
    def pending() -> httpx.Response:
        return json_response([{"ID": 1, "Email": "a@example.com", "Status": "PENDING"}])

    client, fake = make_client(
        [json_response([{"ID": 1, "Email": "a@example.com"}]), pending(), pending(), pending()]
    )

    results = client.check_api.check_emails("a@example.com", 2)

    assert len(fake.requests) == 3, "One POST, then one GET per second until the timeout"
    assert results["a@example.com"].status == EmailCheck.STATUS_PENDING


def test_check_emails_without_any_check(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response([])])

    assert client.check_api.check_emails("a@example.com", 10) == {}
    assert len(fake.requests) == 1
    assert fake.sleeps == []


def test_check_emails_keeps_waiting_after_transient_failures(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response([{"ID": 1, "Email": "a@example.com"}]),
            error(502, "Bad gateway"),
            raise_error(lambda request: httpx.ReadTimeout("timed out", request=request)),
            json_response([done_check(1, "a@example.com", "OK")]),
        ]
    )

    results = client.check_api.check_emails("a@example.com", 60)

    assert fake.sleeps == [1.0, 1.0, 1.0], "One poll per second, failures included"
    assert results["a@example.com"].result == EmailCheckResult.RESULT_OK


def test_check_emails_stops_on_a_client_error(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [json_response([{"ID": 1, "Email": "a@example.com"}]), error(401, "Unauthorized")]
    )

    with pytest.raises(OxiBounceError) as info:
        client.check_api.check_emails("a@example.com", 60)
    assert info.value.http_status == 401


def test_check_emails_gives_up_after_too_many_failures(make_client: ClientFactory) -> None:
    failures = [error(503, "Unavailable") for _ in range(MAX_POLL_FAILURES)]
    client, fake = make_client([json_response([{"ID": 1, "Email": "a@example.com"}]), *failures])

    with pytest.raises(OxiBounceError) as info:
        client.check_api.check_emails("a@example.com")
    assert info.value.http_status == 503
    assert len(fake.sleeps) == MAX_POLL_FAILURES


def test_check_emails_with_more_than_100_addresses(make_client: ClientFactory) -> None:
    emails = [f"user{i}@example.com" for i in range(1, 151)]
    client, fake = make_client(
        [
            json_response([{"ID": i, "Email": f"user{i}@example.com"} for i in range(1, 151)]),
            json_response([done_check(i, f"user{i}@example.com") for i in range(1, 101)]),
            json_response([done_check(i, f"user{i}@example.com") for i in range(101, 151)]),
        ]
    )

    results = client.check_api.check_emails(emails)

    assert len(results) == 150
    assert len(fake.requests) == 3


def test_insufficient_credits_on_post_check(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [error(400, "The analyze can't be realised. Please check the remaining credit")]
    )

    with pytest.raises(OxiBounceError) as caught:
        client.check_api.run_check_async("a@example.com")

    assert caught.value.code == 400
    assert "remaining credit" in caught.value.message
