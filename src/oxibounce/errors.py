"""The only exception raised by the library."""

from __future__ import annotations

import json
from typing import Any, ClassVar

import httpx


class OxiBounceError(Exception):
    """The only exception raised by this library.

    Attributes:
        message: The message sent by the API (e.g. ``"Not enough credit"``), or a message of
            the library.
        code: The HTTP status returned by the API (400, 401, 402, 404, 500…), ``0`` for a
            network error, or ``666`` (:attr:`CODE_LIBRARY`) for an error detected by the
            library itself (file not found, invalid answer, invalid argument).
        http_status: The HTTP status of the response, or ``None`` when no answer was received
            or when the error was detected before sending the request.
        reason: The ``Reason`` sent by the API, when it sends one; for an error detected by the
            library (code 666), one of the ``REASON_*`` constants; otherwise ``None`` (HTTP
            error without reason, "429 Too Many Requests" after the retries, network error).
        details: Additional details sent by the API (its ``DebugDetails`` field), or ``None``.
        response_body: The raw body of the HTTP response, or ``None``.

    For a network error (DNS, connection refused, timeout…), the original ``httpx`` exception
    is available as ``__cause__`` and :attr:`is_network_error` is true.
    """

    #: Code used for the errors detected by the library (missing file, invalid answer…).
    CODE_LIBRARY: ClassVar[int] = 666

    #: The API answered something that is not the expected JSON.
    REASON_INVALID_RESPONSE: ClassVar[str] = "INVALID_RESPONSE"
    #: The file to upload does not exist or cannot be read.
    REASON_FILE_NOT_FOUND: ClassVar[str] = "FILE_NOT_FOUND"
    #: The file to upload is not a valid CSV or JSON list.
    REASON_INVALID_FILE: ClassVar[str] = "INVALID_FILE"
    #: An argument given to the library is invalid.
    REASON_INVALID_ARGUMENT: ClassVar[str] = "INVALID_ARGUMENT"

    def __init__(
        self,
        message: str = "",
        code: int = 0,
        *,
        http_status: int | None = None,
        response_body: str | None = None,
        reason: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.response_body = response_body
        self.reason = reason
        self.details = details

    @property
    def is_network_error(self) -> bool:
        """True if no answer was received from the API (DNS error, timeout, connection refused…).

        The original error is available as ``__cause__``.
        """
        return self.http_status is None and isinstance(self.__cause__, httpx.RequestError)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(message={self.message!r}, code={self.code!r}, "
            f"http_status={self.http_status!r}, reason={self.reason!r})"
        )

    @classmethod
    def _from_response(cls, response: httpx.Response) -> OxiBounceError:
        """Builds the error from an HTTP error answer of the API.

        The API answers errors with ``{"Code": 400, "Message": "..."}``.
        """
        status = response.status_code
        body = response.text
        message = f"HTTP {status} {response.reason_phrase}".strip()
        code = status
        details: Any = None
        reason: str | None = None

        try:
            decoded: Any = json.loads(body)
        except ValueError:
            decoded = None

        if isinstance(decoded, dict):
            fields = {str(key).lower(): value for key, value in decoded.items()}
            api_message = fields.get("message")
            if isinstance(api_message, (str, int, float)) and not isinstance(api_message, bool):
                message = str(api_message)
            api_code = _positive_int(fields.get("code"))
            if api_code is not None:
                code = api_code
            details = fields.get("debugdetails")
            api_reason = fields.get("reason")
            if isinstance(api_reason, str) and api_reason.strip() != "":
                reason = api_reason.strip()
        elif isinstance(decoded, str) and decoded != "":
            message = decoded

        return cls(
            message,
            code,
            http_status=status,
            response_body=body,
            reason=reason,
            details=details,
        )

    @classmethod
    def _from_network_error(cls, error: httpx.RequestError) -> OxiBounceError:
        """Builds the error from a network error (raise it ``from error``)."""
        return cls(f"Unable to reach the OxiBounce API: {error}", 0)

    @classmethod
    def _library(
        cls, message: str, reason: str, response: httpx.Response | None = None
    ) -> OxiBounceError:
        """Builds an error detected by the library (code 666)."""
        return cls(
            message,
            cls.CODE_LIBRARY,
            http_status=response.status_code if response is not None else None,
            response_body=response.text if response is not None else None,
            reason=reason,
        )


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = int(float(value.strip())) if isinstance(value, str) else int(value)
    except (ValueError, OverflowError):
        return None
    return number if number > 0 else None
