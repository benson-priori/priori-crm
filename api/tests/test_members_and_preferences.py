"""Organisation members and personal preferences.

Members (Admin only):
- existing users appear with their current role;
- invitations create the person, a pending membership and a set-password
  link; setting the password accepts the invitation;
- roles change per organisation, and the organisation always keeps an
  active admin; nobody can change themselves;
- deactivation locks the person out of the organisation at once and is
  reversible;
- every change is audited and in the settings history.

Preferences:
- stored per person, only what differs from the defaults;
- the organisation decides whether a personal locale or time zone applies.
"""

from datetime import UTC, datetime, timedelta

from app.common.audit import AuditEvent
from app.common.security import create_access_token, hash_password
from app.constants.enums import UserRole
from app.modules.auth.models import PasswordResetToken, User
from app.modules.auth.service import AuthService
from app.modules.members.models import OrganisationMembership
from app.modules.settings.models import OrganisationSettingsHistory, UserPreference

MEMBERS = "/api/v1/organisation/members"
PREFS = "/api/v1/me/preferences"


def _seed_user(db, email: str, role: UserRole, active: bool = True) -> User:
    user = User(
        email=email,
        password_hash=hash_password("Sup3r!Secret"),
        first_name="Test",
        last_name=role.value.title(),
        role=role.value,
        is_active=active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _by_email(body: dict) -> dict:
    return {m["email"]: m for m in body["members"]}


class TestListing:
    def test_existing_users_appear_with_their_role(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        _seed_user(db, "gone@mail.com", UserRole.MANAGER, active=False)
        _seed_user(db, "operator@mail.com", UserRole.PLATFORM_OPERATOR)

        resp = client.get(MEMBERS, headers=_auth(admin))
        assert resp.status_code == 200
        members = _by_email(resp.json())
        assert set(members) == {"admin@mail.com", "rep@mail.com", "gone@mail.com"}
        assert members["admin@mail.com"]["isYou"] is True
        assert members["rep@mail.com"]["role"] == "member"
        assert members["gone@mail.com"]["status"] == "deactivated"
        assert resp.json()["roles"] == ["admin", "manager", "member"]

    def test_only_admins_manage_members(self, client, db):
        manager = _seed_user(db, "manager@mail.com", UserRole.MANAGER)
        assert client.get(MEMBERS, headers=_auth(manager)).status_code == 403
        resp = client.post(
            MEMBERS,
            json={"email": "x@mail.com", "firstName": "X", "lastName": "Y"},
            headers=_auth(manager),
        )
        assert resp.status_code == 403


class TestInvitations:
    def test_invite_creates_a_pending_member_with_a_link(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.post(
            MEMBERS,
            json={
                "email": "New.Person@Mail.com",
                "firstName": "New",
                "lastName": "Person",
                "role": "manager",
            },
            headers=_auth(admin),
        )
        assert resp.status_code == 201
        member = resp.json()
        assert member["email"] == "new.person@mail.com"
        assert member["role"] == "manager"
        assert member["status"] == "invited"

        user = db.query(User).filter(User.email == "new.person@mail.com").one()
        assert user.role == "manager"
        token = (
            db.query(PasswordResetToken)
            .filter(PasswordResetToken.user_id == user.id)
            .one()
        )
        assert (token.expires_at - datetime.now(UTC)).days >= 6
        assert (
            db.query(AuditEvent).filter(AuditEvent.action == "member_invited").count()
            == 1
        )
        assert {h.section for h in db.query(OrganisationSettingsHistory)} == {"members"}

    def test_setting_the_password_accepts_the_invitation(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.post(
            MEMBERS,
            json={"email": "new@mail.com", "firstName": "New", "lastName": "Person"},
            headers=_auth(admin),
        )
        user = db.query(User).filter(User.email == "new@mail.com").one()
        raw = AuthService(db).issue_set_password_token(user, timedelta(days=7))
        db.commit()

        resp = client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw, "newPassword": "Brand!New#Passw0rd"},
        )
        assert resp.status_code == 200, resp.text
        db.expire_all()
        membership = db.query(OrganisationMembership).filter_by(user_id=user.id).one()
        assert membership.status == "active"

    def test_inviting_an_existing_member_is_a_conflict(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        resp = client.post(
            MEMBERS,
            json={"email": "REP@mail.com", "firstName": "R", "lastName": "P"},
            headers=_auth(admin),
        )
        assert resp.status_code == 409

    def test_resend_only_while_pending(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        rep = _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        client.get(MEMBERS, headers=_auth(admin))
        resp = client.post(
            f"{MEMBERS}/{rep.id}/resend-invitation", headers=_auth(admin)
        )
        assert resp.status_code == 422

        invited = client.post(
            MEMBERS,
            json={"email": "new@mail.com", "firstName": "New", "lastName": "Person"},
            headers=_auth(admin),
        ).json()
        resp = client.post(
            f"{MEMBERS}/{invited['userId']}/resend-invitation", headers=_auth(admin)
        )
        assert resp.status_code == 200
        live = (
            db.query(PasswordResetToken)
            .filter(
                PasswordResetToken.user_id == invited["userId"],
                PasswordResetToken.is_used.is_(False),
            )
            .count()
        )
        assert live == 1


class TestChangingMembers:
    def test_role_change_applies_to_role_checks(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        rep = _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        client.get(MEMBERS, headers=_auth(admin))

        resp = client.patch(
            f"{MEMBERS}/{rep.id}", json={"role": "admin"}, headers=_auth(admin)
        )
        assert resp.status_code == 200
        assert resp.json()["role"] == "admin"
        # The new admin can now manage members.
        assert client.get(MEMBERS, headers=_auth(rep)).status_code == 200

    def test_nobody_changes_themselves(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.get(MEMBERS, headers=_auth(admin))
        resp = client.patch(
            f"{MEMBERS}/{admin.id}", json={"role": "member"}, headers=_auth(admin)
        )
        assert resp.status_code == 403

    def test_another_admin_can_be_deactivated(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        other = _seed_user(db, "other@mail.com", UserRole.ADMIN)
        client.get(MEMBERS, headers=_auth(admin))
        resp = client.patch(
            f"{MEMBERS}/{other.id}",
            json={"status": "deactivated"},
            headers=_auth(admin),
        )
        assert resp.status_code == 200
        assert client.get(MEMBERS, headers=_auth(other)).status_code == 401

    def test_the_organisation_always_keeps_an_active_admin(self, client, db):
        """Through the API an admin always counts too, so the guard is
        defence in depth: exercised here on the service directly."""
        import pytest

        from app.common.exceptions import ValidationException
        from app.modules.members.schemas import MemberUpdate
        from app.modules.members.service import MembersService

        only = _seed_user(db, "only@mail.com", UserRole.ADMIN)
        actor = _seed_user(db, "actor@mail.com", UserRole.MEMBER)
        service = MembersService(db, current_user=actor)
        for change in (
            lambda: service.update(only.id, MemberUpdate(role="member")),
            lambda: service.update(only.id, MemberUpdate(status="deactivated")),
            lambda: service.remove(only.id),
        ):
            with pytest.raises(ValidationException, match="at least one active admin"):
                change()

    def test_deactivation_locks_out_and_is_reversible(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        rep = _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        client.get(MEMBERS, headers=_auth(admin))

        resp = client.patch(
            f"{MEMBERS}/{rep.id}", json={"status": "deactivated"}, headers=_auth(admin)
        )
        assert resp.status_code == 200
        assert client.get("/api/v1/me/context", headers=_auth(rep)).status_code == 401

        resp = client.patch(
            f"{MEMBERS}/{rep.id}", json={"status": "active"}, headers=_auth(admin)
        )
        assert resp.status_code == 200
        assert client.get("/api/v1/me/context", headers=_auth(rep)).status_code == 200


class TestPreferences:
    def test_defaults_and_partial_save(self, client, db):
        rep = _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        resp = client.get(PREFS, headers=_auth(rep))
        assert resp.status_code == 200
        body = resp.json()
        assert body["value"]["textSize"] == 100
        assert body["locked"] == {"locale": False, "timeZone": True}
        assert "/dashboard" in body["landingPages"]

        resp = client.put(
            PREFS,
            json={"value": {"textSize": 125, "density": "compact"}},
            headers=_auth(rep),
        )
        assert resp.status_code == 200
        assert resp.json()["value"]["textSize"] == 125
        row = db.get(UserPreference, rep.id)
        assert row.value == {"text_size": 125, "density": "compact"}

        resp = client.put(
            PREFS,
            json={"value": {"textSize": 100, "density": "comfortable"}},
            headers=_auth(rep),
        )
        assert resp.status_code == 200
        assert db.get(UserPreference, rep.id) is None

    def test_invalid_preferences_name_their_field(self, client, db):
        rep = _seed_user(db, "rep@mail.com", UserRole.MEMBER)
        resp = client.put(
            PREFS, json={"value": {"landingPage": "/admin"}}, headers=_auth(rep)
        )
        assert resp.status_code == 422
        assert resp.json()["details"]["errors"][0]["field"] == "value.landingPage"

    def test_organisation_decides_whether_personal_formats_apply(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.put(
            PREFS,
            json={"value": {"locale": "en-GB", "timeZone": "Europe/London"}},
            headers=_auth(admin),
        )

        screen = client.get("/api/v1/me/context", headers=_auth(admin)).json()["screen"]
        # Locale overrides are allowed by default; time-zone overrides are not.
        assert (screen["locale"], screen["timeZone"]) == ("en-GB", "Africa/Nairobi")

        client.put(
            "/api/v1/settings/locale",
            json={
                "value": {"allowLocaleOverride": False, "allowTimeZoneOverride": True}
            },
            headers=_auth(admin),
        )
        screen = client.get("/api/v1/me/context", headers=_auth(admin)).json()["screen"]
        assert (screen["locale"], screen["timeZone"]) == ("en-KE", "Europe/London")
