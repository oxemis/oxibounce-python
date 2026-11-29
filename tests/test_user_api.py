from __future__ import annotations

from datetime import date

from conftest import ClientFactory, json_response


def test_get_user(make_client: ClientFactory) -> None:
    client, fake = make_client(
        [
            json_response(
                {"Email": "me@example.com", "Credits": 1250, "CreditsValidBefore": "2026-12-31"}
            )
        ]
    )
    user = client.user_api.get_user()

    assert fake.request().method == "GET"
    assert fake.request().url.path == "/user"
    assert user.email == "me@example.com"
    assert user.credits == 1250
    # Last day of validity, inclusive: a calendar day, not an instant.
    assert user.credits_valid_before == date(2026, 12, 31)
    assert type(user.credits_valid_before) is date


def test_credits_valid_before_empty_or_missing(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [
            json_response({"Email": "me@example.com", "Credits": 0, "CreditsValidBefore": ""}),
            json_response({"Email": None, "Credits": None}),
        ]
    )

    assert client.user_api.get_user().credits_valid_before is None

    user = client.user_api.get_user()
    assert user.credits_valid_before is None
    assert user.email == ""
    assert user.credits == 0


def test_keys_are_case_insensitive(make_client: ClientFactory) -> None:
    client, _ = make_client(
        [
            json_response(
                {
                    "email": "me@example.com",
                    "CREDITS": "7",
                    "creditsvalidbefore": "2027-01-15",
                    "New": 1,
                }
            )
        ]
    )
    user = client.user_api.get_user()

    assert user.email == "me@example.com"
    assert user.credits == 7
    assert user.credits_valid_before == date(2027, 1, 15)
