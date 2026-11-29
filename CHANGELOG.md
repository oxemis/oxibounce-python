# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-11-29

First version of the Python wrapper. It covers the same routes and behaviours as version 2.1
of the PHP wrapper (`oxemis/oxibounce`).

### Added

- `check_emails()` keeps waiting when a poll fails for a transient reason (network error, timeout, 429, 5xx):
  the next poll tries again, up to `MAX_POLL_FAILURES` (5) consecutive failures. A 4xx error still ends the
  wait at once, and if nothing could be read before the timeout, the last error is thrown.
- `OxiBounceClient(login, password, *, base_url, timeout, connect_timeout, max_retries,
  user_agent, transport, http_client)`, usable as a context manager; one `httpx.Client` shared
  by all the components; `last_response`, `base_url`, `user_agent`, `auth`.
- `user_api.get_user()` (GET /user): `User` with `email`, `credits` and
  `credits_valid_before`, the last day of validity of the credits, inclusive
  (`datetime.date`, Paris time), or `None` when the account has never received credits.
- `check_api`:
  - `run_check_async()` (POST /check): one address, several separated by `;`, or a list;
    optional advanced analysis (greylisting). The addresses are sent in the body of the
    request, not in the URL;
  - `get_check_result_async()` / `get_check_result_async_from_id()` (GET /check): batches of
    more than 100 IDs are split automatically; unknown IDs are ignored, and the result is `{}`
    when none exists (the API answers 404);
  - `check_emails()`: starts the checks and polls their results every second, with a timeout.
- `list_api` (GET, POST, DELETE /list, GET /list/{id}, GET /list/{id}/results,
  POST /list/{id}/start, POST /list/{id}/stop):
  - `add_list()` uploads a CSV or a JSON file, from a path or from a content (bytes or str)
    with a name; the format is detected from the extension or the content, `.xls` / `.xlsx`
    files and invalid JSON are rejected before sending, and the name of a CSV file always ends
    with `.csv` (required by the API);
  - `get_lists()` returns an empty list when the account has no list (the API answers 404);
  - `get_list()` returns `None` for an unknown list (404 "List not found"); the other routes
    on an unknown list (`get_list_results()`, `start_list()`, `stop_list()`, `delete_list()`)
    raise the 404;
  - `get_list_results()` reads the `Result` field, drops the lines without result
    (duplicates), and accepts the filters `OK`, `KO`, `NOTSURE` in any case (`NOT_SURE`, the
    spelling of the API documentation, is translated); a 204 answer gives an empty list;
  - `start_list()` with optional advanced analysis, `stop_list()`, `delete_list()`: they
    return `None` and raise an `OxiBounceError` on failure, including a failure reported in
    the body of an HTTP 200 answer.
- Frozen dataclasses `User`, `EmailList`, `EmailCheck`, `EmailCheckResult`: keys matched
  without taking the case into account, unknown keys ignored, every field has a default value
  (partial or null `ResultDetails` do not fail), booleans sent as `"Yes"` / `"No"` understood,
  `IsRole` mapped, dates of the lists as aware `datetime` (time zone sent by the API).
- Constants with the values really sent by the API: `EmailCheckResult.RESULT_NOTSURE` is
  `"NOTSURE"` (the API documentation says `NOT_SURE`), `RESULT_EMPTY`, `RESULT_CANCELED`,
  `REASON_*` for the detailed codes, `EmailCheck.STATUS_*` (including `EMPTY`, `DUPLICATE`,
  `INVALID` for list lines), `EmailList.STATUS_*`.
- `OxiBounceError`, the only exception: `code`, `message`, `http_status`, `reason`,
  `details`, `response_body`, `is_network_error`; network errors (DNS, connection refused,
  timeout) are wrapped, with the original `httpx` exception as `__cause__`. `reason` is the
  `Reason` sent by the API, `INVALID_ARGUMENT`, `INVALID_RESPONSE`, `FILE_NOT_FOUND` or
  `INVALID_FILE` for an error detected by the library (code 666), otherwise `None`.
- User-Agent `oxibounce-python/1.0.0 (Python 3.x.y)`, followed by the optional suffix.
- Automatic retry on "429 Too Many Requests", honouring the `Retry-After` header (seconds or
  HTTP date, at most 60 seconds).
- A valid but empty JSON answer (`[]`) is an answer, not an error.
- Type hints (`py.typed`, checked with `mypy --strict`), unit tests with simulated HTTP answers.
