"""Email notifications to people in an organisation.

Each person chooses which notifications they get (Preferences >
Notifications). Notifications go through the email outbox, so they are
queued in the same transaction as the change they describe and retried by
the scheduler if delivery fails.
"""

import logging
import uuid

from sqlalchemy.orm import Session

from app.common import tenancy
from app.common.email_outbox import EmailOutboxService
from app.common.links import frontend_link, organisation_slug

logger = logging.getLogger(__name__)


def wants(db: Session, user_id: uuid.UUID, preference: str) -> bool:
    """Whether the person has ``preference`` (e.g. ``notify_deal_assigned``) on."""
    from app.modules.settings.models import UserPreference
    from app.modules.settings.preferences import UserPreferences
    from app.modules.settings.sections import resolve_model

    row = db.get(UserPreference, user_id)
    return bool(
        getattr(resolve_model(UserPreferences, row.value if row else None), preference)
    )


def recipients(db: Session, preference: str, roles: tuple[str, ...]) -> list:
    """Active members of the organisation in scope, with one of ``roles``,
    who have ``preference`` on."""
    from app.modules.auth.models import User
    from app.modules.members.models import OrganisationMembership

    users = (
        db.query(User)
        .join(OrganisationMembership, OrganisationMembership.user_id == User.id)
        .filter(
            OrganisationMembership.owner_profile_id
            == tenancy.require_organisation_id(db),
            OrganisationMembership.status == "active",
            OrganisationMembership.role.in_(roles),
            User.is_active.is_(True),
        )
        .order_by(User.email)
        .all()
    )
    return [user for user in users if wants(db, user.id, preference)]


def notify(
    db: Session,
    user,
    *,
    subject: str,
    lines: list[str],
    path: str | None = None,
    link_label: str = "Open",
) -> None:
    """Queue a notification email to ``user``, linking into the organisation."""
    body = "\n\n".join(lines)
    if path:
        body += f"\n\n{link_label}: {frontend_link(path, organisation_slug(db))}"
    name = f"{user.first_name}".strip()
    greeting = f"Hi {name},\n\n" if name else ""
    EmailOutboxService(db).enqueue(
        recipient=user.email,
        subject=subject,
        body_text=greeting + body,
        document_type="notification",
    )
    logger.info("Notification queued", extra={"subject": subject})
