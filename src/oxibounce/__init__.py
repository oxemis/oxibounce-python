"""Official Python client for the OxiBounce API (email address verification).

.. code-block:: python

    from oxibounce import OxiBounceClient

    with OxiBounceClient("API_LOGIN", "API_PASSWORD") as client:
        results = client.check_api.check_emails("john.doe@example.com", 10)

See https://api.oxibounce.com/doc/
"""

from ._config import (
    DEFAULT_BASE_URL,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT,
    MAX_CHECK_IDS,
)
from ._version import __version__
from .check_api import MAX_POLL_FAILURES, CheckAPI
from .client import OxiBounceClient
from .errors import OxiBounceError
from .list_api import ListAPI
from .models import EmailCheck, EmailCheckResult, EmailList, User
from .user_api import UserAPI

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT",
    "MAX_CHECK_IDS",
    "MAX_POLL_FAILURES",
    "CheckAPI",
    "EmailCheck",
    "EmailCheckResult",
    "EmailList",
    "ListAPI",
    "OxiBounceClient",
    "OxiBounceError",
    "User",
    "UserAPI",
    "__version__",
]
