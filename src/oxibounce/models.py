"""Objects returned by the library.

Every object is an immutable dataclass whose fields always have a value: a field missing from
the answer of the API, or null, keeps its default value. JSON keys are matched without taking
the case into account, and unknown keys are ignored (the API may add new fields).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, ClassVar

from ._convert import (
    lower_keys,
    pick,
    to_bool,
    to_calendar_day,
    to_datetime,
    to_int,
    to_optional_int,
    to_str,
    to_upper,
)

__all__ = ["EmailCheck", "EmailCheckResult", "EmailList", "User"]


@dataclass(frozen=True)
class User:
    """Your OxiBounce account, as returned by GET /user.

    See https://api.oxibounce.com/doc/#/user
    """

    #: Email associated with the account (``""`` if the account has none).
    email: str = ""
    #: Remaining credits (one credit = one email address checked).
    credits: int = 0
    #: **Last day of validity** of the credits, **inclusive** (Paris time): the credits can
    #: still be used during that whole day and expire the next day. ``None`` when the account
    #: has never received credits.
    credits_valid_before: date | None = None

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> User:
        """Builds the object from a decoded JSON object of the API."""
        fields = lower_keys(data)
        return cls(
            email=to_str(pick(fields, "Email")),
            credits=to_int(pick(fields, "Credits")),
            credits_valid_before=to_calendar_day(pick(fields, "CreditsValidBefore")),
        )


@dataclass(frozen=True)
class EmailList:
    """A list of email addresses uploaded to OxiBounce (GET /list, GET /list/{id}, POST /list).

    Life cycle: IMPORTING (file being read) → WAITING (ready, call ``ListAPI.start_list()``)
    → PENDING (analysis running) → DONE. A stopped list becomes CANCELED; a file in which no
    address was found becomes ERROR.

    See https://api.oxibounce.com/doc/#/list
    """

    #: The analysis is running.
    STATUS_PENDING: ClassVar[str] = "PENDING"
    #: The analysis is complete: get the results with ``ListAPI.get_list_results()``.
    STATUS_DONE: ClassVar[str] = "DONE"
    #: The list is imported and waits for ``ListAPI.start_list()``.
    STATUS_WAITING: ClassVar[str] = "WAITING"
    #: The analysis was stopped with ``ListAPI.stop_list()`` (results available for the
    #: addresses already checked).
    STATUS_CANCELED: ClassVar[str] = "CANCELED"
    #: The file is being imported: wait until the status becomes WAITING.
    STATUS_IMPORTING: ClassVar[str] = "IMPORTING"
    #: The import failed (e.g. no email address found in the file).
    STATUS_ERROR: ClassVar[str] = "ERROR"

    #: ID of the list.
    id: int = 0
    #: Name of the list (based on the file name, without its ".csv" extension).
    name: str = ""
    #: Status of the list (see the ``STATUS_*`` constants).
    status: str = ""
    #: Creation date (time zone given by the API). The API always sends it.
    created_at: datetime | None = None
    #: Date when the analysis was started (``None`` if not started yet).
    started_at: datetime | None = None
    #: Date when the analysis ended (``None`` if not ended yet).
    ended_at: datetime | None = None
    #: Number of lines in the list (``None`` while the list is IMPORTING).
    nb_emails: int | None = None
    #: Number of addresses with an invalid format (``None`` while IMPORTING).
    nb_emails_invalid_format: int | None = None
    #: Number of empty lines (``None`` while IMPORTING).
    nb_emails_empty: int | None = None
    #: Number of duplicate addresses (``None`` while IMPORTING).
    nb_emails_duplicate: int | None = None
    #: Total cost of the list, in credits: the addresses that will really be checked (empty
    #: lines, duplicates and invalid formats are not charged). ``None`` while IMPORTING.
    total_cost: int | None = None

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> EmailList:
        """Builds the object from a decoded JSON object of the API."""
        fields = lower_keys(data)
        return cls(
            id=to_int(pick(fields, "ID")),
            name=to_str(pick(fields, "Name")),
            status=to_upper(pick(fields, "Status")),
            created_at=to_datetime(pick(fields, "CreatedAt")),
            started_at=to_datetime(pick(fields, "StartedAt")),
            ended_at=to_datetime(pick(fields, "EndedAt")),
            nb_emails=to_optional_int(pick(fields, "NbEmails")),
            nb_emails_invalid_format=to_optional_int(pick(fields, "NbEmails_InvalidFormat")),
            nb_emails_empty=to_optional_int(pick(fields, "NbEmails_Empty")),
            nb_emails_duplicate=to_optional_int(pick(fields, "NbEmails_Duplicate")),
            total_cost=to_optional_int(pick(fields, "TotalCost")),
        )


@dataclass(frozen=True)
class EmailCheck:
    """A check started on one email address (answer of POST /check).

    Keep it (or its ID) to get the result later.

    See https://api.oxibounce.com/doc/#/check/post_check
    """

    #: The check is still running.
    STATUS_PENDING: ClassVar[str] = "PENDING"
    #: The check is complete: the result is available.
    STATUS_DONE: ClassVar[str] = "DONE"
    #: List results only: the line of the file was empty (not checked, not charged).
    STATUS_EMPTY: ClassVar[str] = "EMPTY"
    #: List results only: duplicate of another line (not checked, not charged).
    STATUS_DUPLICATE: ClassVar[str] = "DUPLICATE"
    #: List results only: invalid format (not checked online, not charged).
    STATUS_INVALID: ClassVar[str] = "INVALID"

    #: ID of the check (needed to get the result with
    #: ``CheckAPI.get_check_result_async_from_id()``).
    id: int = 0
    #: The email address checked.
    email: str = ""
    #: ``STATUS_PENDING`` or ``STATUS_DONE``; lines of a list result can also be
    #: ``STATUS_EMPTY``, ``STATUS_DUPLICATE`` or ``STATUS_INVALID``.
    status: str = "PENDING"

    @property
    def is_done(self) -> bool:
        """True when the check is complete (status DONE)."""
        return self.status == self.STATUS_DONE

    @property
    def is_pending(self) -> bool:
        """True when the check is still running (status PENDING)."""
        return self.status == self.STATUS_PENDING

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> EmailCheck:
        """Builds the object from a decoded JSON object of the API."""
        fields = lower_keys(data)
        return cls(
            id=to_int(pick(fields, "ID")),
            email=to_str(pick(fields, "Email")),
            status=_status(pick(fields, "Status")),
        )


@dataclass(frozen=True)
class EmailCheckResult(EmailCheck):
    """Result of the check of one email address (GET /check, or a line of GET /list/{id}/results).

    While the status is PENDING, the result fields keep their default values (``""`` for
    strings, ``False`` for booleans).

    See https://api.oxibounce.com/doc/#/check/get_check
    """

    #: The tests indicate that the address is valid and works.
    RESULT_OK: ClassVar[str] = "OK"
    #: The address does not work (or no longer works), or is classified as dangerous.
    RESULT_KO: ClassVar[str] = "KO"
    #: Impossible to know whether the address works without really sending a message
    #: (see ``reason``, e.g. ``REASON_ACCEPT_ALL``). The API sends ``"NOTSURE"``, without
    #: underscore (its documentation says ``NOT_SURE``).
    RESULT_NOTSURE: ClassVar[str] = "NOTSURE"
    #: List results only: the line of the file was empty.
    RESULT_EMPTY: ClassVar[str] = "EMPTY"
    #: List results only: the list was stopped before this address was checked.
    RESULT_CANCELED: ClassVar[str] = "CANCELED"

    #: The address is valid.
    REASON_OK: ClassVar[str] = "OK"
    #: The server accepts every address of the domain, even invented ones (result NOTSURE,
    #: the address can be used).
    REASON_ACCEPT_ALL: ClassVar[str] = "ACCEPT_ALL"
    #: The recipient server says that the mailbox does not exist.
    REASON_DOES_NOT_EXIST: ClassVar[str] = "ERR_DOESNOTEXIST"
    #: The domain has no mail server.
    REASON_NO_MX: ClassVar[str] = "ERR_NO_MX"
    #: The address has an invalid format.
    REASON_INVALID_FORMAT: ClassVar[str] = "ERR_INVALID_FORMAT"
    #: Disposable address.
    REASON_DISPOSABLE: ClassVar[str] = "ERR_DISPOSABLE"
    #: Prefix of the codes of dangerous addresses (ERR_DONOTSEND_1, ERR_DONOTSEND_99…):
    #: do not send.
    REASON_DO_NOT_SEND_PREFIX: ClassVar[str] = "ERR_DONOTSEND_"
    #: The mail server of the domain is known as dangerous.
    REASON_MX_LISTED: ClassVar[str] = "ERR_MX_LISTED"
    #: Domain known to trap unsolicited emails.
    REASON_SVD: ClassVar[str] = "ERR_SVD"
    #: The recipient server did not answer our check.
    REASON_BL: ClassVar[str] = "ERR_BL"
    #: The server delays its answer on purpose (greylisting): the address is probably valid.
    REASON_GREYLIST: ClassVar[str] = "ERR_GREYLIST"
    #: The server refuses that its addresses are checked.
    REASON_CANT_CHECK_ONLINE: ClassVar[str] = "ERR_CANTCHECKONLINE"
    #: The server did not answer in time.
    REASON_TIMEOUT: ClassVar[str] = "ERR_TIMEOUT"
    #: Connection to the server impossible.
    REASON_CONNECTION: ClassVar[str] = "ERR_CNX"
    #: The server closed the connection before the end of the check.
    REASON_DISCONNECTED: ClassVar[str] = "ERR_DISCONNECTED"
    #: The tests could not conclude.
    REASON_NO_RESULT: ClassVar[str] = "ERR_NORESULT"
    #: A previous sending to this address already bounced.
    REASON_BOUNCE: ClassVar[str] = "ERR_BOUNCE"
    #: Temporary bounce (mailbox full, server unavailable).
    REASON_SOFT_BOUNCE: ClassVar[str] = "ERR_SOFTBOUNCE"
    #: Bounce of unknown cause.
    REASON_UNKNOWN_BOUNCE: ClassVar[str] = "ERR_UNKNOWN_BOUNCE"
    #: No test server was available.
    REASON_NO_SERVER_AVAILABLE: ClassVar[str] = "ERR_NOSERVERAVAILABLE"
    #: Internal error on OxiBounce side: the address was not judged.
    REASON_INTERNAL: ClassVar[str] = "ERR_INTERNAL"
    #: Prefix of the internal error codes (SYSERR_CANTCHECKONLINE, SYSERR_DISCONNECTED…).
    REASON_SYSTEM_ERROR_PREFIX: ClassVar[str] = "SYSERR_"
    #: List results only: the list was stopped before this address was checked.
    REASON_CANCELED: ClassVar[str] = "CANCELED"
    #: List results only: empty line.
    REASON_EMPTY: ClassVar[str] = "EMPTY"

    #: ``RESULT_OK``, ``RESULT_KO`` or ``RESULT_NOTSURE`` (list results can also be
    #: ``RESULT_EMPTY`` or ``RESULT_CANCELED``); ``""`` while the check is PENDING.
    #: For more details, see ``reason``.
    result: str = ""
    #: Domain of the address.
    domain: str = ""
    #: The address is a disposable address. Disposable addresses can be dangerous because they
    #: are not necessarily associated with a single recipient (it is sometimes enough to know
    #: the address to read its content). Never send confidential information to them.
    is_disposable: bool = False
    #: The address has a valid format.
    is_format_valid: bool = False
    #: The address is a "free" address, not associated with a particular company.
    is_freemail: bool = False
    #: The address or its domain is identified as potentially dangerous. It is strongly
    #: recommended not to send to these addresses, to preserve your reputation.
    is_risky: bool = False
    #: The address seems to belong to a robot rather than a person or a department.
    #: Spamtraps hide behind some of these addresses: be very careful.
    is_robot: bool = False
    #: The address is that of a department or a generic address (contact@…).
    is_role: bool = False
    #: The email system of the owner of the address, when identified (e.g. "Microsoft").
    mail_system: str = ""
    #: Detailed reason of the result (see the ``REASON_*`` constants), e.g. ``"ACCEPT_ALL"``,
    #: ``"ERR_DOESNOTEXIST"``. Full list:
    #: https://faq.oxemis.com/en/faq/oxibounce/documentation-oxibounce-return-codes
    reason: str = ""
    #: For an invalid address, a suggested correction (gmial.com → gmail.com for example).
    #: To be used with caution, after a manual validation. ``""`` when there is none.
    suggestion: str = ""

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> EmailCheckResult:
        """Builds the object from a decoded JSON object of the API.

        The details are read from the ``ResultDetails`` sub-object; every field is optional
        (partial or null details keep the default values).
        """
        fields = lower_keys(data)
        raw_details = pick(fields, "ResultDetails", "ResultDetail")
        details = lower_keys(raw_details) if isinstance(raw_details, Mapping) else {}

        def detail(*names: str) -> Any:
            value = pick(details, *names)
            return value if value is not None else pick(fields, names[0])

        return cls(
            id=to_int(pick(fields, "ID")),
            email=to_str(pick(fields, "Email")),
            status=_status(pick(fields, "Status")),
            result=to_upper(pick(fields, "Result")),
            domain=to_str(detail("Domain")),
            is_disposable=to_bool(detail("IsDisposable")),
            is_format_valid=to_bool(detail("IsFormatValid")),
            is_freemail=to_bool(detail("IsFreemail")),
            is_risky=to_bool(detail("IsRisky")),
            is_robot=to_bool(detail("IsRobot")),
            is_role=to_bool(detail("IsRole")),
            mail_system=to_str(detail("MailSystem", "ResultMailSystem")),
            reason=to_str(detail("Reason", "ResultDetail")),
            suggestion=to_str(detail("Suggestion")),
        )


def _status(value: Any) -> str:
    status = to_upper(value)
    return status if status != "" else EmailCheck.STATUS_PENDING
