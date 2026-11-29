from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import ClientFactory, error, json_response, query
from oxibounce import EmailCheck, EmailCheckResult, EmailList, OxiBounceError

CSV = "name;email\nAlice;alice@example.com\nBob;bob@example.com\n"
JSON = (
    '[\n  {"name": "Alice", "email": "alice@example.com"},\n'
    '  {"name": "Bob", "email": "bob@example.com"}\n]\n'
)


def api_list(list_id: int, status: str = "DONE") -> dict[str, Any]:
    """A list, as returned by the API."""
    return {
        "Name": "My list",
        "ID": list_id,
        "Status": status,
        "CreatedAt": "2026-11-29 10:00:00 CET",
        "StartedAt": "2026-07-01 10:05:00 CEST",
        "EndedAt": None,
        "NbEmails": 100,
        "NbEmails_Empty": 2,
        "NbEmails_Duplicate": 3,
        "NbEmails_InvalidFormat": 5,
        "TotalCost": 90,
    }


def ok() -> httpx.Response:
    return json_response({"Code": 200, "Message": "OK"})


def describe(request: httpx.Request) -> tuple[str, str, dict[str, str]]:
    return request.method, request.url.path, query(request)


def write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# --- GET /list, GET /list/{id}


def test_get_lists(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response([api_list(1), api_list(2, "WAITING")])])
    lists = client.list_api.get_lists()

    assert describe(fake.request()) == ("GET", "/list", {})
    assert len(lists) == 2
    first = lists[0]
    assert first.id == 1
    assert first.name == "My list"
    assert first.status == EmailList.STATUS_DONE
    assert first.created_at == datetime(2026, 11, 29, 10, 0, tzinfo=timezone(timedelta(hours=1)))
    assert first.created_at is not None and first.created_at.tzname() == "CET"
    assert first.started_at == datetime(2026, 7, 1, 10, 5, tzinfo=timezone(timedelta(hours=2)))
    assert first.ended_at is None
    assert first.nb_emails == 100
    assert first.nb_emails_empty == 2
    assert first.nb_emails_duplicate == 3
    assert first.nb_emails_invalid_format == 5
    assert first.total_cost == 90
    assert lists[1].status == EmailList.STATUS_WAITING


def test_get_lists_without_any_list(make_client: ClientFactory) -> None:
    # The API answers 404 "List not found" when the account has no list (its doc says 204).
    client, fake = make_client(
        [error(404, "List not found"), httpx.Response(204), json_response([])]
    )

    assert client.list_api.get_lists() == []
    assert client.list_api.get_lists() == []
    assert client.list_api.get_lists() == []
    assert len(fake.requests) == 3


def test_get_lists_other_errors_are_raised(make_client: ClientFactory) -> None:
    client, _ = make_client([error(401, "Invalid credentials")])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.get_lists()

    assert caught.value.code == 401


def test_get_list_while_importing(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(
                {
                    "Name": "x",
                    "ID": 3,
                    "Status": "IMPORTING",
                    "CreatedAt": "2026-11-29 10:00:00 CET",
                    "StartedAt": None,
                    "EndedAt": None,
                    "NbEmails": None,
                    "NbEmails_Empty": None,
                    "NbEmails_Duplicate": None,
                    "NbEmails_InvalidFormat": None,
                    "TotalCost": None,
                }
            )
        ]
    )
    email_list = client.list_api.get_list("3")

    assert fake.request().url.path == "/list/3"
    assert email_list.status == EmailList.STATUS_IMPORTING
    assert email_list.nb_emails is None
    assert email_list.total_cost is None


def test_missing_fields_keep_default_values(make_client: ClientFactory) -> None:
    client, _ = make_client([json_response({"ID": 3})])
    email_list = client.list_api.get_list(3)

    assert email_list.name == ""
    assert email_list.status == ""
    assert email_list.created_at is None


def test_list_ids_are_url_encoded(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response(api_list(1))])
    client.list_api.get_list("a/b c")

    assert fake.request().url.raw_path == b"/list/a%2Fb%20c"


def test_get_unknown_list(make_client: ClientFactory) -> None:
    client, _ = make_client([error(404, "List not found"), error(401, "Invalid credentials")])

    assert client.list_api.get_list(999) is None

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.get_list(999)
    assert caught.value.code == 401


@pytest.mark.parametrize("action", ["start_list", "stop_list", "delete_list", "get_list_results"])
def test_other_routes_on_an_unknown_list_raise(make_client: ClientFactory, action: str) -> None:
    client, _ = make_client([error(404, "List not found")])

    with pytest.raises(OxiBounceError) as caught:
        getattr(client.list_api, action)(999)

    assert caught.value.code == 404


# --- POST /list


def test_add_json_list(make_client: ClientFactory, tmp_path: Path) -> None:
    client, fake = make_client([json_response(api_list(7, "IMPORTING"))])
    email_list = client.list_api.add_list(write(tmp_path, "list.json", JSON))

    request = fake.request()
    assert (request.method, request.url.path) == ("POST", "/list")
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    body = request.content.decode()
    assert 'name="file"; filename="list.json"' in body
    assert "Content-Type: application/json" in body
    assert "alice@example.com" in body
    assert email_list.id == 7
    assert email_list.status == EmailList.STATUS_IMPORTING


def test_add_csv_list_with_name(make_client: ClientFactory, tmp_path: Path) -> None:
    client, fake = make_client(
        [json_response(api_list(8, "IMPORTING")), json_response(api_list(9, "IMPORTING"))]
    )
    path = write(tmp_path, "list.csv", CSV)
    client.list_api.add_list(path)
    client.list_api.add_list(str(path), "Customers 2026")

    first = fake.request(0).content.decode()
    assert 'filename="list.csv"' in first
    assert "Content-Type: text/csv" in first
    assert 'filename="Customers 2026.csv"' in fake.request(1).content.decode()


def test_add_list_detects_csv_content_without_extension(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client, fake = make_client([json_response(api_list(8, "IMPORTING"))])
    client.list_api.add_list(write(tmp_path, "emails.txt", "alice@example.com\nbob@example.com\n"))

    body = fake.request().content.decode()
    assert 'filename="emails.txt.csv"' in body, "The API only accepts CSV names ending with .csv"
    assert "Content-Type: text/csv" in body


def test_add_list_detects_json_content_without_extension(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client, fake = make_client([json_response(api_list(8, "IMPORTING"))])
    client.list_api.add_list(write(tmp_path, "export.txt", "  " + JSON))

    body = fake.request().content.decode()
    assert 'filename="export.txt"' in body
    assert "Content-Type: application/json" in body


def test_add_list_from_content(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(api_list(1, "IMPORTING")),
            json_response(api_list(2, "IMPORTING")),
            json_response(api_list(3, "IMPORTING")),
        ]
    )
    client.list_api.add_list(content=CSV.encode(), name="Customers")
    client.list_api.add_list(content=JSON, name="Customers")
    client.list_api.add_list(content="alice@example.com", name="prospects.json.csv")

    first = fake.request(0).content.decode()
    assert 'filename="Customers.csv"' in first
    assert "Content-Type: text/csv" in first
    assert "Bob;bob@example.com" in first

    second = fake.request(1).content.decode()
    assert 'filename="Customers"' in second
    assert "Content-Type: application/json" in second

    assert 'filename="prospects.json.csv"' in fake.request(2).content.decode()


def test_add_list_arguments(make_client: ClientFactory, tmp_path: Path) -> None:
    client, fake = make_client([])
    path = write(tmp_path, "list.csv", CSV)

    for call in (
        lambda: client.list_api.add_list(),
        lambda: client.list_api.add_list(path, content=CSV),
        lambda: client.list_api.add_list(content=CSV),
        lambda: client.list_api.add_list(content=CSV, name="  "),
    ):
        with pytest.raises(OxiBounceError) as caught:
            call()
        assert caught.value.code == OxiBounceError.CODE_LIBRARY
        assert caught.value.reason == OxiBounceError.REASON_INVALID_ARGUMENT

    assert fake.requests == []


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        (None, None, OxiBounceError.REASON_FILE_NOT_FOUND),
        ("not-an-array.json", '{"email": "alice@example.com"}', OxiBounceError.REASON_INVALID_FILE),
        ("empty.json", "[]", OxiBounceError.REASON_INVALID_FILE),
        ("broken.json", "[{", OxiBounceError.REASON_INVALID_FILE),
        ("broken.txt", "[{", OxiBounceError.REASON_INVALID_FILE),
        ("customers.xlsx", "PK", OxiBounceError.REASON_INVALID_FILE),
    ],
)
def test_add_list_rejects_invalid_files(
    make_client: ClientFactory, tmp_path: Path, name: str | None, content: str | None, reason: str
) -> None:
    client, fake = make_client([])
    path = (
        tmp_path / "missing.csv"
        if name is None or content is None
        else write(tmp_path, name, content)
    )

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.add_list(path)

    assert caught.value.code == OxiBounceError.CODE_LIBRARY
    assert caught.value.reason == reason
    assert fake.requests == []


def test_add_list_upload_error_from_api(make_client: ClientFactory, tmp_path: Path) -> None:
    client, _ = make_client([error(400, "Le format de votre fichier est invalide")])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.add_list(write(tmp_path, "list.csv", CSV))

    assert caught.value.code == 400
    assert caught.value.message == "Le format de votre fichier est invalide"


def test_retried_upload_sends_the_whole_file_again(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client, fake = make_client(
        [httpx.Response(429, headers={"Retry-After": "0"}), json_response(api_list(8, "IMPORTING"))]
    )
    client.list_api.add_list(write(tmp_path, "list.csv", CSV))

    assert len(fake.requests) == 2
    assert "bob@example.com" in fake.request(1).content.decode()


# --- start, stop, delete


def test_start_stop_delete(make_client: ClientFactory) -> None:
    client, fake = make_client([ok(), ok(), ok(), httpx.Response(204)])

    assert client.list_api.start_list("5") is None
    assert client.list_api.start_list(5, True) is None
    assert client.list_api.stop_list("5") is None
    assert client.list_api.delete_list("5") is None

    assert describe(fake.request(0)) == ("POST", "/list/5/start", {})
    assert describe(fake.request(1)) == ("POST", "/list/5/start", {"adv": "1"})
    assert describe(fake.request(2)) == ("POST", "/list/5/stop", {})
    assert describe(fake.request(3)) == ("DELETE", "/list/5", {})


def test_action_answer_with_an_error_code(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [json_response({"Code": 500, "Message": "Failed"}), json_response(False)]
    )

    # HTTP 200, but the API reports a failure in the body: an error, like an HTTP error.
    with pytest.raises(OxiBounceError) as caught:
        client.list_api.delete_list(5)
    assert (caught.value.code, caught.value.http_status) == (500, 200)
    assert caught.value.message == "Failed"
    assert caught.value.reason is None

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.stop_list(5)
    assert caught.value.code == OxiBounceError.CODE_LIBRARY
    assert caught.value.reason == OxiBounceError.REASON_INVALID_RESPONSE


def test_start_list_not_enough_credit(make_client: ClientFactory) -> None:
    client, _ = make_client([error(402, "Not enough credit")])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.start_list("5")

    assert caught.value.code == 402
    assert caught.value.message == "Not enough credit"
    assert caught.value.reason is None


def test_delete_list_in_progress(make_client: ClientFactory) -> None:
    client, _ = make_client([error(400, "List in progress, please stop it first")])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.delete_list(5)

    assert caught.value.code == 400


# --- GET /list/{id}/results


def test_get_list_results(make_client: ClientFactory) -> None:
    # Lines as returned by GET /list/{id}/results: the key is "Result" (capital R).
    rows = [
        {
            "ID": 1,
            "Email": "ok@example.com",
            "Status": "DONE",
            "Result": "OK",
            "ResultDetails": {
                "Domain": "example.com",
                "IsRole": True,
                "IsRisky": False,
                "IsRobot": False,
                "IsFreemail": False,
                "Suggestion": "",
                "IsDisposable": False,
                "Reason": "OK",
                "IsFormatValid": True,
                "MailSystem": "Google",
            },
        },
        {
            "ID": 2,
            "Email": "catchall@example.com",
            "Status": "DONE",
            "Result": "NOTSURE",
            "ResultDetails": {"Reason": "ACCEPT_ALL"},
        },
        {
            "ID": 3,
            "Email": "not-an-address",
            "Status": "INVALID",
            "Result": "KO",
            "ResultDetails": {"Reason": "ERR_INVALID_FORMAT"},
        },
        {
            "ID": 4,
            "Email": "ok@example.com",
            "Status": "DUPLICATE",
            "Result": None,
            "ResultDetails": None,
        },
    ]
    client, fake = make_client([json_response(api_list(5)), json_response(rows)])

    results = client.list_api.get_list_results("5")

    assert describe(fake.request(0)) == ("GET", "/list/5", {})
    assert describe(fake.request(1)) == ("GET", "/list/5/results", {})
    assert len(results) == 3, "The duplicate has no result"
    assert results[0].email == "ok@example.com"
    assert results[0].result == EmailCheckResult.RESULT_OK
    assert results[0].is_role
    assert results[0].mail_system == "Google"
    assert results[1].result == EmailCheckResult.RESULT_NOTSURE
    assert results[1].reason == EmailCheckResult.REASON_ACCEPT_ALL
    assert results[2].status == EmailCheck.STATUS_INVALID
    assert results[2].reason == EmailCheckResult.REASON_INVALID_FORMAT


def test_get_list_results_of_a_canceled_list(make_client: ClientFactory) -> None:
    rows = [
        {
            "ID": 1,
            "Email": "a@example.com",
            "Status": "DONE",
            "Result": "CANCELED",
            "ResultDetails": {"Reason": "CANCELED"},
        }
    ]
    client, _ = make_client([json_response(api_list(5, "CANCELED")), json_response(rows)])

    results = client.list_api.get_list_results(5)

    assert results[0].result == EmailCheckResult.RESULT_CANCELED
    assert results[0].reason == EmailCheckResult.REASON_CANCELED


def test_get_list_results_filter(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(api_list(5)),
            json_response([]),
            json_response(api_list(5)),
            json_response([]),
            json_response(api_list(5)),
            httpx.Response(204),
        ]
    )

    assert client.list_api.get_list_results("5", EmailCheckResult.RESULT_NOTSURE) == []
    assert client.list_api.get_list_results("5", "NOT_SURE") == []
    assert client.list_api.get_list_results("5", " ko ") == []

    assert query(fake.request(1)) == {"filter": "NOTSURE"}
    assert query(fake.request(3)) == {"filter": "NOTSURE"}, "NOT_SURE is translated"
    assert query(fake.request(5)) == {"filter": "KO"}


def test_get_list_results_invalid_filter(make_client: ClientFactory) -> None:
    client, fake = make_client([])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.get_list_results("5", "MAYBE")

    assert caught.value.message == "Filter must be OK, KO or NOTSURE"
    assert caught.value.reason == OxiBounceError.REASON_INVALID_ARGUMENT
    assert fake.requests == []


def test_get_list_results_of_a_list_not_finished(make_client: ClientFactory) -> None:
    client, fake = make_client([json_response(api_list(5, "PENDING"))])

    with pytest.raises(OxiBounceError) as caught:
        client.list_api.get_list_results("5")

    assert caught.value.message == "The list must be DONE or CANCELED"
    assert len(fake.requests) == 1
