from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone

import pytest

import oxibounce
from oxibounce import EmailCheck, EmailCheckResult, EmailList, User
from oxibounce._convert import to_bool, to_calendar_day, to_datetime, to_int, to_optional_int

CET = timezone(timedelta(hours=1))
CEST = timezone(timedelta(hours=2))


def test_public_api() -> None:
    for name in oxibounce.__all__:
        assert hasattr(oxibounce, name), name
    assert oxibounce.__version__ == "1.0.0"
    assert oxibounce.DEFAULT_BASE_URL == "https://api.oxibounce.com"
    assert oxibounce.MAX_CHECK_IDS == 100
    # Only the reasons of the errors detected by the library.
    reasons = sorted(name for name in vars(oxibounce.OxiBounceError) if name.startswith("REASON_"))
    assert reasons == [
        "REASON_FILE_NOT_FOUND",
        "REASON_INVALID_ARGUMENT",
        "REASON_INVALID_FILE",
        "REASON_INVALID_RESPONSE",
    ]


def test_constants_are_the_values_of_the_api() -> None:
    assert EmailCheckResult.RESULT_NOTSURE == "NOTSURE"
    assert (EmailCheckResult.RESULT_OK, EmailCheckResult.RESULT_KO) == ("OK", "KO")
    assert EmailCheckResult.STATUS_DONE == EmailCheck.STATUS_DONE == "DONE"
    assert EmailCheck.STATUS_PENDING == "PENDING"
    assert EmailCheckResult.REASON_ACCEPT_ALL == "ACCEPT_ALL"
    for status in ("PENDING", "DONE", "WAITING", "CANCELED", "IMPORTING", "ERROR"):
        assert getattr(EmailList, "STATUS_" + status) == status


def test_objects_are_frozen_and_constants_are_not_fields() -> None:
    user = User(email="me@example.com")
    with pytest.raises(dataclasses.FrozenInstanceError):
        user.email = "other@example.com"  # type: ignore[misc]

    names = [field.name for field in dataclasses.fields(EmailCheckResult)]
    assert names[:3] == ["id", "email", "status"]
    assert "RESULT_OK" not in names
    assert dataclasses.asdict(EmailCheckResult())["is_role"] is False


def test_from_api_ignores_unknown_and_invalid_values() -> None:
    email_list = EmailList.from_api({"id": "12", "NBEMAILS": "abc", "TotalCost": 1.0, "Other": [1]})
    assert email_list.id == 12
    assert email_list.nb_emails is None
    assert email_list.total_cost == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-11-29 10:00:00 CET", datetime(2026, 11, 29, 10, tzinfo=CET)),
        ("2026-07-01 10:00:00 CEST", datetime(2026, 7, 1, 10, tzinfo=CEST)),
        ("2026-11-29 09:00:00 UTC", datetime(2026, 11, 29, 9, tzinfo=timezone.utc)),
        (
            "2026-11-29T10:00:00+05:30",
            datetime(2026, 11, 29, 10, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        ),
        ("2026-11-29T10:00:00Z", datetime(2026, 11, 29, 10, tzinfo=timezone.utc)),
        (
            "2026-11-29 10:00:00.250 -0300",
            datetime(2026, 11, 29, 10, 0, 0, 250000, tzinfo=timezone(timedelta(hours=-3))),
        ),
        # Without a time zone: Paris time, CET in winter, CEST in summer.
        ("2026-11-29 10:00:00", datetime(2026, 11, 29, 10, tzinfo=CET)),
        ("2026-07-01 10:00", datetime(2026, 7, 1, 10, tzinfo=CEST)),
        ("2026-03-29", datetime(2026, 3, 29, tzinfo=CET)),
        ("", None),
        ("not a date", None),
        ("2026-13-45 10:00:00 CET", None),
        (None, None),
        (12, None),
    ],
)
def test_to_datetime(value: object, expected: datetime | None) -> None:
    result = to_datetime(value)
    assert result == expected
    if result is not None:
        assert result.tzinfo is not None
        assert expected is not None and result.utcoffset() == expected.utcoffset()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-31", date(2026, 12, 31)),
        ("2026-12-31 00:00:00", date(2026, 12, 31)),
        # The day as written by the API, whatever follows it.
        ("2026-12-31T23:30:00Z", date(2026, 12, 31)),
        # Not starting with a day: the instant, read in Paris time.
        (datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc), date(2027, 1, 1)),
        (date(2026, 5, 1), date(2026, 5, 1)),
        ("", None),
        (None, None),
        ("soon", None),
    ],
)
def test_to_calendar_day(value: object, expected: date | None) -> None:
    assert to_calendar_day(value) == expected


def test_scalar_conversions() -> None:
    assert to_bool("Yes") is True
    assert to_bool("no") is False
    assert to_bool(1) is True
    assert to_bool("maybe", True) is True
    assert to_int("12.7") == 12
    assert to_int(" 7 ") == 7
    assert to_int(True) == 1
    assert to_int("nan") == 0
    assert to_int(None, 5) == 5
    assert to_optional_int("") is None
    assert to_optional_int(float("inf")) is None
