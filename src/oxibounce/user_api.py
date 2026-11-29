"""Your OxiBounce account: https://api.oxibounce.com/doc/#/user"""

from __future__ import annotations

from ._component import Component
from .models import User

__all__ = ["UserAPI"]


class UserAPI(Component):
    """Your OxiBounce account (credits, validity of the credits)."""

    def get_user(self) -> User:
        """Gets information about your account: email, remaining credits and last day of
        validity of the credits (inclusive, Paris time).

        Route: GET /user — https://api.oxibounce.com/doc/#/user/get_user

        Returns:
            The current user information.

        Raises:
            OxiBounceError: 401 when the API login / password are invalid, 0 on network error.
        """
        return User.from_api(self._expect_object(self._request("GET", "/user"), "/user"))
