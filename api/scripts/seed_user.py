"""Env-guarded management script for seeding a development user.

Plaintext-password seeding must never live in the production ``AuthService``,
so it is isolated here behind an explicit environment guard. The script
refuses to run when ``ENVIRONMENT == "production"``.

Usage::

    python -m scripts.seed_user --email frank@mail.com --password securepass1
    python -m scripts.seed_user  # uses SEED_USER_EMAIL / SEED_USER_PASSWORD env vars
"""

import argparse
import logging
import os
import sys

from app.common import tenancy
from app.common.database import get_db_context
from app.common.security import hash_password
from app.constants.enums import UserRole
from app.lib.config import settings
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID, OwnerProfile

logger = logging.getLogger(__name__)


def seed_user(
    email: str,
    password: str,
    first_name: str = "Anthony",
    last_name: str = "Maina",
    role: UserRole | None = None,
) -> None:
    """Create a user if one does not already exist. Development use only."""
    if settings.ENVIRONMENT == "production":
        raise SystemExit(
            "Refusing to seed a user: ENVIRONMENT is 'production'. "
            "This script is for development/staging only."
        )

    with tenancy.organisation_scope(FIRST_ORGANISATION_ID), get_db_context() as db:
        existing = db.query(User).filter(User.email == email).first()
        if existing is not None:
            user = existing
            if role is not None:
                user.role = role
            logger.info("User already exists: %s", email)
        else:
            user = User(
                email=email,
                password_hash=hash_password(password),
                first_name=first_name,
                last_name=last_name,
                role=role or UserRole.MEMBER,
            )
            db.add(user)
            db.flush()
            logger.info("Seeded user: %s", email)

        if user.role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.MEMBER):
            profile = db.get(OwnerProfile, FIRST_ORGANISATION_ID)
            if profile is not None:
                membership_id = (FIRST_ORGANISATION_ID, user.id)
                membership = db.get(OrganisationMembership, membership_id)
                if membership is None:
                    db.add(
                        OrganisationMembership(
                            owner_profile_id=FIRST_ORGANISATION_ID,
                            user_id=user.id,
                            role=role.value if role is not None else str(user.role),
                            status="active" if user.is_active else "deactivated",
                        )
                    )
                elif role is not None:
                    membership.role = role.value
        # get_db_context() owns the commit on successful exit.


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed a development user.")
    parser.add_argument(
        "--email",
        default=os.getenv("SEED_USER_EMAIL"),
        help="Email for the seeded user (or set SEED_USER_EMAIL).",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("SEED_USER_PASSWORD"),
        help="Password for the seeded user (or set SEED_USER_PASSWORD).",
    )
    parser.add_argument("--first-name", default="Frank")
    parser.add_argument("--last-name", default="Degods")
    parser.add_argument(
        "--role",
        choices=(UserRole.ADMIN.value, UserRole.MANAGER.value, UserRole.MEMBER.value),
        help="Tenant role for a new user, or an explicit role update.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    if not args.email or not args.password:
        raise SystemExit(
            "Both --email and --password (or SEED_USER_EMAIL / "
            "SEED_USER_PASSWORD) are required."
        )

    seed_user(
        email=args.email,
        password=args.password,
        first_name=args.first_name,
        last_name=args.last_name,
        role=UserRole(args.role) if args.role else None,
    )


if __name__ == "__main__":
    main()
