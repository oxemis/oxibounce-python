"""HTTP transport shared by all the components of a client (internal).

- one ``httpx.Client`` per :class:`~oxibounce.OxiBounceClient`;
- HTTP errors (4xx / 5xx) and network errors become an :class:`~oxibounce.OxiBounceError`;
- "429 Too Many Requests" is retried, honouring the ``Retry-After`` header.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from ._config import MAX_RETRY_DELAY
from .errors import OxiBounceError

#: A file part of a multipart upload: (file name, content, content type).
FilePart = tuple[str, bytes, str]


class Transport:
    """Sends the requests of every component of a client. Not part of the public API."""

    def __init__(
        self,
        *,
        base_url: str,
        authorization: str,
        user_agent: str,
        timeout: float,
        connect_timeout: float,
        max_retries: int,
        transport: httpx.BaseTransport | None,
        http_client: httpx.Client | None,
    ) -> None:
        if transport is not None and http_client is not None:
            raise ValueError("Give either transport or http_client, not both")

        self._owns_client = http_client is None
        self._http = (
            http_client
            if http_client is not None
            else httpx.Client(
                transport=transport,
                timeout=httpx.Timeout(timeout, connect=connect_timeout),
            )
        )
        self._base_url = base_url
        self._headers = {
            "Authorization": authorization,
            "User-Agent": user_agent,
            "Accept": "application/json",
        }
        self._max_retries = max(0, max_retries)
        #: Function used to wait, in seconds (replaced by the tests).
        self._sleep: Callable[[float], None] = time.sleep
        self.last_response: httpx.Response | None = None

    def send(
        self,
        method: str,
        route: str,
        *,
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        files: Mapping[str, FilePart] | None = None,
    ) -> httpx.Response:
        """Sends a request and returns the response (status < 400).

        Raises:
            OxiBounceError: On HTTP error (code = HTTP status) or network error (code = 0).
        """
        attempt = 0
        while True:
            request_options: dict[str, Any] = {"headers": self._headers}
            if params:
                request_options["params"] = dict(params)
            if data is not None:
                request_options["data"] = dict(data)
            if files is not None:
                request_options["files"] = dict(files)

            try:
                response = self._http.request(method, self._base_url + route, **request_options)
            except httpx.RequestError as error:
                raise OxiBounceError._from_network_error(error) from error

            self.last_response = response

            if response.status_code == 429 and attempt < self._max_retries:
                attempt += 1
                self._sleep(_retry_delay(response, attempt))
                continue

            if response.status_code >= 400:
                raise OxiBounceError._from_response(response)

            return response

    def sleep(self, seconds: float) -> None:
        """Waits for the given number of seconds (polling of ``CheckAPI.check_emails()``)."""
        self._sleep(seconds)

    def close(self) -> None:
        """Closes the HTTP client, unless it was given by the caller."""
        if self._owns_client:
            self._http.close()


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    """Delay before the next attempt: Retry-After (seconds or HTTP date), else 1, 2, 4… seconds."""
    header = response.headers.get("Retry-After", "").strip()
    if header != "":
        if header.isascii() and header.isdigit():
            return min(float(header), MAX_RETRY_DELAY)
        try:
            when: datetime | None = parsedate_to_datetime(header)
        except (TypeError, ValueError, IndexError):
            when = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            seconds = (when - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, min(seconds, MAX_RETRY_DELAY))

    return min(float(2 ** (attempt - 1)), MAX_RETRY_DELAY)
