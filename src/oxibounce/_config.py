"""Library-wide constants."""

from __future__ import annotations

import platform
from typing import Final

from ._version import __version__

#: Default base URL of the OxiBounce API.
DEFAULT_BASE_URL: Final = "https://api.oxibounce.com"

#: Default total timeout of a request, in seconds.
DEFAULT_TIMEOUT: Final = 30.0

#: Default connection timeout, in seconds.
DEFAULT_CONNECT_TIMEOUT: Final = 10.0

#: Default number of retries when the API answers "429 Too Many Requests".
DEFAULT_MAX_RETRIES: Final = 3

#: Maximum number of test IDs accepted by GET /check in one call
#: (the library splits larger batches).
MAX_CHECK_IDS: Final = 100

#: Longest wait between two retries on "429 Too Many Requests", in seconds.
MAX_RETRY_DELAY: Final = 60.0

#: User-Agent header, without the optional suffix: library, version and environment.
USER_AGENT: Final = f"oxibounce-python/{__version__} (Python {platform.python_version()})"
