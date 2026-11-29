"""Base class of the API components (internal)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx

from ._http import FilePart, Transport
from .errors import OxiBounceError


class Component:
    """Base class of ``UserAPI``, ``CheckAPI`` and ``ListAPI``.

    All the components of a client share its transport.
    """

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def _request(
        self,
        method: str,
        route: str,
        *,
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        files: Mapping[str, FilePart] | None = None,
    ) -> Any:
        """Sends a request and decodes its JSON answer (``None`` for a 204 / empty answer)."""
        response = self._transport.send(method, route, params=params, data=data, files=files)
        return self._decode(response)

    @staticmethod
    def _decode(response: httpx.Response) -> Any:
        """Decodes a JSON answer. A 204 or an empty body gives ``None``; valid but "empty" JSON
        (``[]``, ``0``, ``false``) is returned as is.
        """
        if response.status_code == 204 or response.content.strip() == b"":
            return None
        try:
            return json.loads(response.content)
        except ValueError:
            raise OxiBounceError._library(
                f"Invalid JSON answer from API: {response.text[:500]}",
                OxiBounceError.REASON_INVALID_RESPONSE,
                response,
            ) from None

    def _expect_object(self, answer: Any, route: str) -> dict[str, Any]:
        """Raises when the answer is not a JSON object."""
        if not isinstance(answer, dict):
            raise OxiBounceError._library(
                f"Unexpected answer from API for {route} (an object was expected)",
                OxiBounceError.REASON_INVALID_RESPONSE,
                self._transport.last_response,
            )
        return answer

    def _expect_list_of_objects(self, answer: Any, route: str) -> list[dict[str, Any]]:
        """Keeps the objects of a JSON array answer (``None`` / 204 gives an empty list)."""
        if answer is None:
            return []
        if isinstance(answer, dict):
            # A single object where an array was expected: be tolerant.
            return [answer]
        if not isinstance(answer, list):
            raise OxiBounceError._library(
                f"Unexpected answer from API for {route} (an array was expected)",
                OxiBounceError.REASON_INVALID_RESPONSE,
                self._transport.last_response,
            )
        return [item for item in answer if isinstance(item, dict)]

    def _expect_success(self, answer: Any) -> None:
        """Raises when an "action" answer (``{"Code": 200, "Message": "OK"}``) reports a failure.

        An empty answer (204) is a success.
        """
        if answer is None:
            return
        code: int | None = 200
        message = "The API reported a failure"
        reason: str | None = None
        if isinstance(answer, dict):
            fields = {str(key).lower(): value for key, value in answer.items()}
            raw_code = fields.get("code", 200)
            try:
                code = (
                    int(float(raw_code))
                    if isinstance(raw_code, (int, float, str)) and not isinstance(raw_code, bool)
                    else None
                )
            except (ValueError, OverflowError):
                code = None
            if isinstance(fields.get("message"), str) and fields["message"] != "":
                message = fields["message"]
            if isinstance(fields.get("reason"), str) and fields["reason"].strip() != "":
                reason = fields["reason"].strip()
        elif answer is False:
            code = None
        if code is not None and 200 <= code < 300:
            return

        response = self._transport.last_response
        if code is None or code <= 0:
            # No usable code: an answer that the library cannot read.
            code = OxiBounceError.CODE_LIBRARY
            reason = reason or OxiBounceError.REASON_INVALID_RESPONSE
        raise OxiBounceError(
            message,
            code,
            http_status=response.status_code if response is not None else None,
            response_body=response.text if response is not None else None,
            reason=reason,
        )
