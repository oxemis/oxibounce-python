"""API client for OxiBounce."""

from __future__ import annotations

import base64
from types import TracebackType

import httpx

from ._config import (
    DEFAULT_BASE_URL,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT,
    USER_AGENT,
)
from ._http import Transport
from .check_api import CheckAPI
from .list_api import ListAPI
from .user_api import UserAPI

__all__ = ["OxiBounceClient"]


class OxiBounceClient:
    """API client for OxiBounce.

    .. code-block:: python

        from oxibounce import OxiBounceClient

        with OxiBounceClient("API_LOGIN", "API_PASSWORD") as client:
            user = client.user_api.get_user()

    All the components (:attr:`user_api`, :attr:`check_api`, :attr:`list_api`) share one HTTP
    client. See https://api.oxibounce.com/doc/
    """

    #: Your OxiBounce account (credits, validity of the credits).
    user_api: UserAPI
    #: Check email addresses one by one (synchronously or asynchronously).
    check_api: CheckAPI
    #: Upload lists of email addresses, run their analysis and download the results.
    list_api: ListAPI

    def __init__(
        self,
        login: str,
        password: str,
        *,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        user_agent: str | None = None,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        """
        Args:
            login: Your API login (created in your account, OxiBounce section).
            password: Your API password.
            base_url: URL of the API (default ``https://api.oxibounce.com``).
            timeout: Total timeout of a request, in seconds (default 30).
            connect_timeout: Connection timeout, in seconds (default 10).
            max_retries: Retries when the API answers "429 Too Many Requests" (default 3,
                the ``Retry-After`` header is honoured).
            user_agent: Text appended to the User-Agent header (e.g. ``"my-app/1.2"``).
            transport: An ``httpx`` transport, e.g. ``httpx.MockTransport`` in tests.
            http_client: An ``httpx.Client`` to use instead of the one created by the library
                (its own timeouts apply; it is not closed by :meth:`close`). Cannot be
                combined with ``transport``.

        Raises:
            ValueError: When both ``transport`` and ``http_client`` are given.
        """
        self._auth = base64.b64encode(f"{login}:{password}".encode()).decode("ascii")
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._user_agent = USER_AGENT
        if user_agent is not None and user_agent.strip() != "":
            self._user_agent += " " + user_agent.strip()

        self._transport = Transport(
            base_url=self._base_url,
            authorization="Basic " + self._auth,
            user_agent=self._user_agent,
            timeout=float(timeout),
            connect_timeout=float(connect_timeout),
            max_retries=max_retries,
            transport=transport,
            http_client=http_client,
        )

        self.user_api = UserAPI(self._transport)
        self.check_api = CheckAPI(self._transport)
        self.list_api = ListAPI(self._transport)

    @property
    def auth(self) -> str:
        """Base64 of ``login:password``.

        It is the value sent after ``Basic`` in the Authorization header.
        """
        return self._auth

    @property
    def base_url(self) -> str:
        """Base URL of the API (without trailing slash)."""
        return self._base_url

    @property
    def user_agent(self) -> str:
        """User-Agent header sent with every request."""
        return self._user_agent

    @property
    def last_response(self) -> httpx.Response | None:
        """Last HTTP response received from the API (status, headers, body), or ``None``.

        Useful for debugging.
        """
        return self._transport.last_response

    def close(self) -> None:
        """Closes the HTTP connections (unless the ``httpx.Client`` was given by you)."""
        self._transport.close()

    def __enter__(self) -> OxiBounceClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"OxiBounceClient(base_url={self._base_url!r})"
