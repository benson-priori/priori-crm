"""The refresh token as an httpOnly cookie (ADR-0023).

A client asks for it with the ``X-Session-Cookie: 1`` header: the refresh
token then travels only in the cookie and never in a response body, so no
script on the page can read it. Without the header the endpoints take and
return the token in the body, as before.

Three things keep another site from using the cookie:

- ``SameSite=Strict``: the browser does not send it from another site.
- The header is required to read it, and is deliberately absent from
  ``CORS_ALLOW_HEADERS``. A browser refuses to send it across origins, so a
  sibling subdomain (same site, other origin) cannot spend the cookie either.
- ``__Host-``: only this exact host, over HTTPS, can set it.

So the web app must be served from the API's own origin, as it is in every
deployment; in development the Vite proxy does it.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request, Response

from app.common.exceptions import UnauthorizedException
from app.common.security import decode_refresh_token
from app.lib.config import settings

SESSION_COOKIE_HEADER = "X-Session-Cookie"


class SessionCookie:
    """Reads and writes the refresh-token cookie for one request."""

    def __init__(self, request: Request, response: Response) -> None:
        self._request = request
        self._response = response
        self.wanted = request.headers.get(SESSION_COOKIE_HEADER) == "1"

    @staticmethod
    def _secure() -> bool:
        return settings.ENVIRONMENT in ("staging", "production")

    @classmethod
    def name(cls) -> str:
        return "__Host-priori_session" if cls._secure() else "priori_session"

    def presented(self, body_token: str | None) -> str | None:
        """The refresh token of this request, from the place the client uses."""
        if self.wanted:
            return self._request.cookies.get(self.name())
        return body_token

    def required(self, body_token: str | None) -> str:
        token = self.presented(body_token)
        if not token:
            raise UnauthorizedException("Invalid or expired refresh token.")
        return token

    def deliver(self, refresh_token: str | None) -> str | None:
        """What the response body carries: nothing once the cookie holds it.

        A remembered session gets a cookie that lasts as long as the token.
        Otherwise the cookie ends with the browser.
        """
        if not self.wanted or refresh_token is None:
            return refresh_token
        payload = decode_refresh_token(refresh_token)
        max_age = None
        if payload.get("remember"):
            max_age = int(payload["exp"]) - int(datetime.now(UTC).timestamp())
        self._response.set_cookie(
            self.name(),
            refresh_token,
            max_age=max_age,
            path="/",
            secure=self._secure(),
            httponly=True,
            samesite="strict",
        )
        return None

    def clear(self) -> None:
        if self.wanted:
            self._response.delete_cookie(
                self.name(),
                path="/",
                secure=self._secure(),
                httponly=True,
                samesite="strict",
            )

    @contextmanager
    def cleared_when_refused(self) -> Iterator[None]:
        """Drop the cookie when its token is refused (401).

        A spent token left in the browser would be presented again later and
        end the person's sessions on every device.
        """
        try:
            yield
        except UnauthorizedException as exc:
            if self.wanted:
                gone = Response()
                SessionCookie(self._request, gone).clear()
                exc.headers["Set-Cookie"] = gone.headers["set-cookie"]
            raise


SessionCookieDep = Annotated[SessionCookie, Depends(SessionCookie)]
