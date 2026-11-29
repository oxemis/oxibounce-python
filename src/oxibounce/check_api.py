"""Check email addresses one by one: https://api.oxibounce.com/doc/#/check"""

from __future__ import annotations

import time
from collections.abc import Iterable

from ._component import Component
from ._config import MAX_CHECK_IDS
from .errors import OxiBounceError
from .models import EmailCheck, EmailCheckResult

__all__ = ["CheckAPI"]


class CheckAPI(Component):
    """Check email addresses one by one, synchronously or asynchronously.

    The "async" in the method names means that the check runs in the background on the
    OxiBounce side: these methods are ordinary (blocking) Python methods.
    """

    def run_check_async(
        self, emails: str | Iterable[str], advanced: bool = False
    ) -> list[EmailCheck]:
        """Starts the check of one or several addresses, without waiting for the result.

        Keep the returned objects (or their IDs) to get the results with
        :meth:`get_check_result_async`. One credit is used per address. To check many
        addresses, prefer the lists (``client.list_api``).

        Route: POST /check — https://api.oxibounce.com/doc/#/check/post_check
        The addresses are sent in the body of the request (not in the URL).

        Args:
            emails: The address to check; several addresses separated by ``";"``, or an
                iterable of addresses.
            advanced: Advanced analysis using greylisting (more reliable, slower).

        Returns:
            One :class:`EmailCheck` per address (keep its ``id`` to get the result).

        Raises:
            OxiBounceError: 400 when no address is given or the credits are insufficient,
                401, 0 on network error.
        """
        form = {"email": ";".join(_split_list(emails))}
        if advanced:
            form["adv"] = "1"

        checks = self._expect_list_of_objects(self._request("POST", "/check", data=form), "/check")
        return [EmailCheck.from_api(check) for check in checks]

    def get_check_result_async(
        self, email_checks: Iterable[EmailCheck | int | str]
    ) -> dict[str, EmailCheckResult]:
        """Gets the status and, when available, the result of checks started with
        :meth:`run_check_async`.

        Batches of more than 100 checks are split automatically (the API accepts 100 IDs per
        call).

        Args:
            email_checks: The checks you want the result of (:class:`EmailCheck` objects or IDs).

        Returns:
            The status of the checks, indexed by email address (``{}`` when none is found).

        Raises:
            OxiBounceError: 0 on network error.
        """
        ids = [
            str(check.id) if isinstance(check, EmailCheck) else str(check) for check in email_checks
        ]
        return self.get_check_result_async_from_id(";".join(ids))

    def get_check_result_async_from_id(self, ids: str | int) -> dict[str, EmailCheckResult]:
        """Gets the status and, when available, the result of checks from their IDs.

        Batches of more than 100 IDs are split automatically (the API accepts 100 IDs per call).
        The result is indexed by email address: if the same address was checked several times,
        only one result is kept for it.

        Route: GET /check — https://api.oxibounce.com/doc/#/check/get_check

        Args:
            ids: The ID of the check; several IDs separated by ``";"`` (e.g. ``"19211;19212"``).

        Returns:
            The status of the checks, indexed by email address. IDs unknown to the API are
            ignored: ``{}`` when none of them exists (the API answers 404).

        Raises:
            OxiBounceError: 400 when no ID is given, 0 on network error.
        """
        unique = list(dict.fromkeys(_split_list(str(ids))))
        if not unique:
            # Let the API answer its usual error ("Missing parameter : id").
            unique = [""]

        results: dict[str, EmailCheckResult] = {}
        for start in range(0, len(unique), MAX_CHECK_IDS):
            chunk = unique[start : start + MAX_CHECK_IDS]
            try:
                answer = self._request("GET", "/check", params={"id": ";".join(chunk)})
            except OxiBounceError as error:
                if error.http_status == 404:
                    # None of the IDs of this batch exists: the other batches may have results.
                    continue
                raise

            for test in self._expect_list_of_objects(answer, "/check"):
                result = EmailCheckResult.from_api(test)
                results[result.email] = result

        return results

    def check_emails(
        self, emails: str | Iterable[str], timeout: float = 0, advanced: bool = False
    ) -> dict[str, EmailCheckResult]:
        """Checks addresses and waits for the results, at most ``timeout`` seconds.

        Wrapper of the "async" methods: the checks are started, then their results are polled
        every second. If the timeout is reached, some checks MAY still be PENDING (consider
        them as NOTSURE, or keep their ID to get the result later): some checks take time
        because of the complexity of the tests.

        Args:
            emails: The addresses to check (separated by ``";"``, or an iterable).
            timeout: Time allowed for the checks, in seconds. ``0`` means no timeout.
            advanced: Advanced analysis using greylisting (more reliable, slower).

        Returns:
            The results of the checks, indexed by email address.

        Raises:
            OxiBounceError: See :meth:`run_check_async` and :meth:`get_check_result_async`.
        """
        tests = self.run_check_async(emails, advanced)
        if not tests:
            return {}

        start = time.monotonic()
        waited = 0.0
        results: dict[str, EmailCheckResult] = {}
        read = False
        failures = 0
        last_error: OxiBounceError | None = None

        while True:
            # A check needs at least one second.
            self._transport.sleep(1.0)
            waited += 1.0

            # A transient failure (network error, timeout, 429, 5xx) does not end the wait:
            # the addresses are already charged, the next poll will try again.
            done = False
            try:
                results = self.get_check_result_async(tests)
                read = True
                failures = 0
                done = not any(result.is_pending for result in results.values())
            except OxiBounceError as e:
                failures += 1
                if not _is_transient_failure(e) or failures >= MAX_POLL_FAILURES:
                    raise
                last_error = e

            if not done and timeout > 0:
                elapsed = max(time.monotonic() - start, waited)
                if elapsed >= timeout:
                    if not read and last_error is not None:
                        # Nothing could be read at all.
                        raise last_error
                    # Timeout reached: return what we have.
                    done = True

            if done:
                return results


MAX_POLL_FAILURES = 5
"""Consecutive transient failures tolerated while :meth:`CheckAPI.check_emails` waits."""


def _is_transient_failure(e: OxiBounceError) -> bool:
    """Network error, timeout, 429 or 5xx: worth polling again."""
    status = e.http_status
    return e.is_network_error or status == 429 or (status is not None and status >= 500)


def _split_list(values: str | Iterable[object]) -> list[str]:
    """Splits ``"a;b;c"`` (or an iterable) into a list of trimmed, non-empty values."""
    items: Iterable[object] = [values] if isinstance(values, str) else values
    result: list[str] = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            continue
        for value in str(item).split(";"):
            value = value.strip()
            if value != "":
                result.append(value)
    return result
