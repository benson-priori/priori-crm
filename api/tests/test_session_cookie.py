"""The refresh token in an httpOnly cookie (ADR-0023)."""

import uuid

import pytest

from app.common.security import decode_refresh_token
from app.lib.config import settings
from app.modules.auth.service import AuthService, _refresh_token_denylist
from app.modules.auth.session_cookie import SESSION_COOKIE_HEADER, SessionCookie
from app.modules.owner.models import FIRST_ORGANISATION_ID
from tests.conftest import create_organisation
from tests.test_auth import _login_and_capture_otp, _seed_user
from tests.test_organisations import _join

COOKIE = "priori_session"
IN_COOKIE = {SESSION_COOKIE_HEADER: "1"}
EMAIL = "frank@mail.com"


def _sign_in(client, **body):
    code = _login_and_capture_otp(client)
    response = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": EMAIL, "code": code, **body},
        headers=IN_COOKIE,
    )
    assert response.status_code == 200, response.text
    return response


def _post(client, path, body=None):
    return client.post(f"/api/v1/auth/{path}", json=body or {}, headers=IN_COOKIE)


def _present(client, token):
    """Put ``token`` in the browser as its session cookie."""
    client.cookies.clear()
    client.cookies.set(COOKIE, token)


@pytest.fixture(autouse=True)
def _no_cookies_left(client):
    client.cookies.clear()
    yield
    client.cookies.clear()


class TestSignIn:
    def test_the_token_is_in_the_cookie_and_not_in_the_body(self, client, db):
        _seed_user(db)
        response = _sign_in(client)
        assert response.json()["access_token"]
        assert response.json()["refresh_token"] is None
        assert client.cookies[COOKIE] not in response.text
        attributes = response.headers["set-cookie"].lower()
        assert "httponly" in attributes
        assert "samesite=strict" in attributes
        assert "path=/" in attributes
        assert "domain=" not in attributes

    def test_the_cookie_ends_with_the_browser_unless_remembered(self, client, db):
        _seed_user(db)
        assert "max-age" not in _sign_in(client).headers["set-cookie"].lower()
        remembered = _sign_in(client, remember_me=True)
        assert "max-age" in remembered.headers["set-cookie"].lower()

    def test_without_the_header_nothing_changes(self, client, db):
        _seed_user(db)
        code = _login_and_capture_otp(client)
        response = client.post(
            "/api/v1/auth/verify-otp", json={"email": EMAIL, "code": code}
        )
        assert response.json()["refresh_token"]
        assert "set-cookie" not in response.headers

    def test_staging_and_production_use_a_host_only_secure_cookie(
        self, client, db, monkeypatch
    ):
        _seed_user(db)
        monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
        attributes = _sign_in(client).headers["set-cookie"]
        assert attributes.startswith("__Host-priori_session=")
        assert "secure" in attributes.lower()

    def test_other_origins_may_not_send_the_header(self):
        allowed = {h.lower() for h in settings.cors_allow_headers_list}
        assert SESSION_COOKIE_HEADER.lower() not in allowed


class TestRefresh:
    def test_a_refresh_replaces_the_cookie(self, client, db):
        _seed_user(db)
        _sign_in(client, remember_me=True)
        before = client.cookies[COOKIE]
        response = _post(client, "refresh")
        assert response.status_code == 200, response.text
        assert response.json()["refresh_token"] is None
        assert client.cookies[COOKIE] != before
        # Staying signed in survives the rotation.
        assert "max-age" in response.headers["set-cookie"].lower()

    def test_the_cookie_alone_is_not_enough(self, client, db):
        _seed_user(db)
        _sign_in(client)
        assert client.post("/api/v1/auth/refresh", json={}).status_code == 401

    def test_a_second_tab_is_told_to_try_again(self, client, db):
        user = _seed_user(db)
        _sign_in(client)
        spent = client.cookies[COOKIE]
        assert _post(client, "refresh").status_code == 200
        current = client.cookies[COOKIE]

        _present(client, spent)
        second = _post(client, "refresh")
        assert second.status_code == 409
        assert second.json()["error_code"] == "SESSION_REFRESHED"
        assert "set-cookie" not in second.headers
        assert _refresh_token_denylist().get_fence(f"user:{user.id}") is None

        _present(client, current)
        assert _post(client, "refresh").status_code == 200

    def test_a_cookie_spent_earlier_ends_the_session_and_is_removed(
        self, client, db, monkeypatch
    ):
        # The record of a recent refresh has run out.
        monkeypatch.setattr(
            AuthService, "_race_key", staticmethod(lambda _payload: str(uuid.uuid4()))
        )
        user = _seed_user(db)
        _sign_in(client)
        spent = client.cookies[COOKIE]
        assert _post(client, "refresh").status_code == 200

        _present(client, spent)
        response = _post(client, "refresh")
        assert response.status_code == 401
        assert 'priori_session=""' in response.headers["set-cookie"]
        assert _refresh_token_denylist().get_fence(f"user:{user.id}") is not None


class TestSwitchAndLogout:
    def test_switching_spends_and_replaces_the_cookie(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        user = _seed_user(db)
        _join(db, user, beta.id)
        _sign_in(client, organisation="first", remember_me=True)
        response = _post(
            client, "switch-organisation", {"organisation_id": str(beta.id)}
        )
        assert response.status_code == 200, response.text
        assert response.json()["refresh_token"] is None
        payload = decode_refresh_token(client.cookies[COOKIE])
        assert payload["org"] == str(beta.id)
        assert payload["remember"] is True

    def test_choosing_an_organisation_sets_the_cookie(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        user = _seed_user(db)
        _join(db, user, beta.id)
        choice = _sign_in(client)
        assert "set-cookie" not in choice.headers
        response = _post(
            client,
            "select-organisation",
            {
                "choice_token": choice.json()["choice_token"],
                "organisation_id": str(FIRST_ORGANISATION_ID),
                "remember_me": True,
            },
        )
        assert response.json()["refresh_token"] is None
        assert "max-age" in response.headers["set-cookie"].lower()

    def test_logout_revokes_the_token_and_removes_the_cookie(self, client, db):
        _seed_user(db)
        _sign_in(client)
        token = client.cookies[COOKIE]
        assert _post(client, "logout").status_code == 200
        assert COOKIE not in client.cookies
        _present(client, token)
        assert _post(client, "refresh").status_code == 401

    def test_logout_without_a_session_is_fine(self, client):
        assert _post(client, "logout").status_code == 200


def test_the_cookie_name_is_plain_in_development():
    assert SessionCookie.name() == COOKIE
