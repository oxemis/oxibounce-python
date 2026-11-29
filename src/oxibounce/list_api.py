"""Upload lists of addresses, run their analysis and get the results:
https://api.oxibounce.com/doc/#/list
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePath
from urllib.parse import quote

from ._component import Component
from .errors import OxiBounceError
from .models import EmailCheckResult, EmailList

__all__ = ["ListAPI"]

# Filters accepted by get_list_results() (the legacy spelling "NOT_SURE" is also accepted).
_FILTERS = (
    EmailCheckResult.RESULT_OK,
    EmailCheckResult.RESULT_KO,
    EmailCheckResult.RESULT_NOTSURE,
)

_UTF8_BOM = b"\xef\xbb\xbf"


class ListAPI(Component):
    """Upload lists of email addresses, run their analysis and get the results."""

    def get_lists(self) -> list[EmailList]:
        """Gets all the lists of your account.

        Route: GET /list — https://api.oxibounce.com/doc/#/list/get_list

        Returns:
            The lists (an empty list when the account has none).

        Raises:
            OxiBounceError: 401, 0 on network error.
        """
        try:
            answer = self._request("GET", "/list")
        except OxiBounceError as error:
            if error.http_status == 404:
                # The API answers "404 List not found" when the account has no list.
                return []
            raise

        return [EmailList.from_api(item) for item in self._expect_list_of_objects(answer, "/list")]

    def get_list(self, list_id: int | str) -> EmailList | None:
        """Gets a list by its ID (use it to follow the import and the analysis).

        Route: GET /list/{id} — https://api.oxibounce.com/doc/#/list/get_list__id_

        Args:
            list_id: The ID of the list.

        Returns:
            The list information, or ``None`` when the list does not exist (the API answers
            404 "List not found").

        Raises:
            OxiBounceError: 401, 0 on network error.
        """
        try:
            return self._fetch_list(list_id)
        except OxiBounceError as error:
            if error.http_status == 404:
                return None
            raise

    def _fetch_list(self, list_id: int | str) -> EmailList:
        """GET /list/{id}; a 404 is an error."""
        route = _list_route(list_id)
        return EmailList.from_api(self._expect_object(self._request("GET", route), route))

    def add_list(
        self,
        file: str | os.PathLike[str] | None = None,
        name: str | None = None,
        *,
        content: bytes | str | None = None,
    ) -> EmailList:
        """Uploads a list of email addresses, as a CSV or a JSON file.

        - CSV: one address per line, or several columns separated by ``,``, ``;``, tab or
          ``|`` (the column holding the addresses is detected automatically, a header row is
          optional). Maximum size: 20 MB.
        - JSON: an array of objects having an ``email`` property; other properties are kept
          with the address. Example: ``[{"name": "Alice", "email": "alice@example.com"}]``.

        Give either the path of a file, or its ``content`` (bytes or str) with a ``name``.
        The format is detected from the extension (``.csv`` / ``.json``) of the file, or of
        the name when a content is given, else from the content itself.

        The list is created with the status IMPORTING, then becomes WAITING: call
        :meth:`start_list` to run the analysis (nothing is charged before).

        Route: POST /list — https://api.oxibounce.com/doc/#/list/post_list

        Args:
            file: Path of the CSV or JSON file.
            name: Name of the list (default: the file name). Required with ``content``.
            content: Content of the file, instead of a path.

        Returns:
            The list information.

        Raises:
            OxiBounceError: 666 when the file cannot be read or is not a valid JSON array, or
                when the arguments are invalid; 400 when the API rejects the file (format, size).
        """
        if (file is None) == (content is None):
            raise OxiBounceError._library(
                "Give either the path of a file or its content",
                OxiBounceError.REASON_INVALID_ARGUMENT,
            )

        clean_name = name.strip() if name is not None and name.strip() != "" else None

        if file is not None:
            path = Path(file)
            try:
                raw = path.read_bytes()
            except OSError:
                raise OxiBounceError._library(
                    f"File not found: {path}", OxiBounceError.REASON_FILE_NOT_FOUND
                ) from None
            label = path.name
            extension = path.suffix.lower()
        else:
            if clean_name is None:
                raise OxiBounceError._library(
                    "A name is required when the content of the list is given",
                    OxiBounceError.REASON_INVALID_ARGUMENT,
                )
            raw = content.encode("utf-8") if isinstance(content, str) else bytes(content or b"")
            label = clean_name
            extension = PurePath(clean_name).suffix.lower()

        file_name = clean_name if clean_name is not None else label

        if _is_json(raw, extension, label):
            content_type = "application/json"
        else:
            # The API only accepts CSV files whose name ends with ".csv"
            # (it removes this extension from the list name).
            content_type = "text/csv"
            if not file_name.lower().endswith(".csv"):
                file_name += ".csv"

        answer = self._request("POST", "/list", files={"file": (file_name, raw, content_type)})
        return EmailList.from_api(self._expect_object(answer, "/list"))

    def delete_list(self, list_id: int | str) -> None:
        """Deletes a list by its ID (a list being analysed must be stopped first).

        Route: DELETE /list/{id} — https://api.oxibounce.com/doc/#/list/delete_list__id_

        Args:
            list_id: The ID of the list.

        Raises:
            OxiBounceError: 404 when the list does not exist, 400 "List in progress, please
                stop it first".
        """
        self._expect_success(self._request("DELETE", _list_route(list_id)))

    def get_list_results(
        self, list_id: int | str, filter_on: str | None = None
    ) -> list[EmailCheckResult]:
        """Gets the results of a list. The list must be DONE or CANCELED (for a CANCELED list,
        the addresses that were not checked have the result ``RESULT_CANCELED``).

        Lines without any result (duplicates) are not returned. Each result is an
        :class:`EmailCheckResult`; its ``status`` is DONE for a checked address, or EMPTY /
        INVALID for a line rejected during the import.

        Route: GET /list/{id}/results — https://api.oxibounce.com/doc/#/list/get_list__id__results

        Args:
            list_id: The ID of the list.
            filter_on: Keep only one result: ``"OK"``, ``"KO"`` or ``"NOTSURE"`` (use the
                ``EmailCheckResult.RESULT_*`` constants), in any case. ``None``: every result.

        Returns:
            The results of the list (an empty list when nothing matches).

        Raises:
            OxiBounceError: 666 when the filter is invalid or the list is not DONE / CANCELED,
                404 when the list does not exist.
        """
        filter_value: str | None = None
        if filter_on is not None and filter_on.strip() != "":
            filter_value = filter_on.strip().upper()
            if filter_value == "NOT_SURE":
                # Spelling of the API documentation; the API itself expects "NOTSURE".
                filter_value = EmailCheckResult.RESULT_NOTSURE
            if filter_value not in _FILTERS:
                raise OxiBounceError._library(
                    "Filter must be OK, KO or NOTSURE", OxiBounceError.REASON_INVALID_ARGUMENT
                )

        # Check that the list exists and is DONE or CANCELED.
        email_list = self._fetch_list(list_id)
        if email_list.status not in (EmailList.STATUS_DONE, EmailList.STATUS_CANCELED):
            raise OxiBounceError._library(
                "The list must be DONE or CANCELED", OxiBounceError.REASON_INVALID_ARGUMENT
            )

        route = _list_route(list_id) + "/results"
        answer = self._request(
            "GET", route, params={"filter": filter_value} if filter_value is not None else None
        )

        results = (
            EmailCheckResult.from_api(row) for row in self._expect_list_of_objects(answer, route)
        )
        return [result for result in results if result.result != ""]

    def start_list(self, list_id: int | str, advanced: bool = False) -> None:
        """Starts the analysis of a list. The list must be WAITING; the credits are used at this
        step (one per address, see ``EmailList.total_cost``).

        Route: POST /list/{id}/start — https://api.oxibounce.com/doc/#/list/post_list__id__start

        Args:
            list_id: The ID of the list.
            advanced: Advanced analysis using greylisting (more reliable, slower).

        Raises:
            OxiBounceError: 402 "Not enough credit", 400 when the list is not WAITING ("List
                already in progress", "List import in progress"…), 404.
        """
        params = {"adv": "1"} if advanced else None
        self._expect_success(self._request("POST", _list_route(list_id) + "/start", params=params))

    def stop_list(self, list_id: int | str) -> None:
        """Stops the analysis of a list (its status becomes CANCELED).

        Route: POST /list/{id}/stop — https://api.oxibounce.com/doc/#/list/post_list__id__stop

        Args:
            list_id: The ID of the list.

        Raises:
            OxiBounceError: 400 "List not in progress", 404.
        """
        self._expect_success(self._request("POST", _list_route(list_id) + "/stop"))


def _list_route(list_id: int | str) -> str:
    return "/list/" + quote(str(list_id).strip(), safe="")


def _is_json(raw: bytes, extension: str, label: str) -> bool:
    """True when the file holds JSON: extension .json, or content starting with "[" or "{".

    A JSON file must be a non-empty array.
    """
    if extension in (".xlsx", ".xls"):
        raise OxiBounceError._library(
            f"Only CSV and JSON files can be uploaded (convert {label} to CSV)",
            OxiBounceError.REASON_INVALID_FILE,
        )
    if extension == ".csv":
        return False

    if extension != ".json":
        start = raw[:64]
        if start.startswith(_UTF8_BOM):
            start = start[len(_UTF8_BOM) :]
        if not start.lstrip().startswith((b"[", b"{")):
            return False

    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError is a ValueError
        data = None
    if not isinstance(data, list) or not data:
        raise OxiBounceError._library(
            'The JSON file must contain a non-empty array of objects having an "email" property',
            OxiBounceError.REASON_INVALID_FILE,
        )
    return True
