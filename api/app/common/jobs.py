"""Scheduled work, run once for each organisation.

The scheduler calls the internal endpoints with the shared secret and no
organisation. Each job runs the work separately in every active
organisation that has the module on, in its own transaction, so one
organisation's failure neither stops nor rolls back the others.
"""

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.common import tenancy
from app.constants.enums import ModuleKey, OwnerStatus

logger = logging.getLogger(__name__)


def for_each_organisation(
    db: Session,
    work: Callable[[Any], int],
    module: ModuleKey | None = None,
) -> dict[str, int | str]:
    """Run ``work(profile)`` in every active organisation (with ``module`` on).

    Returns each organisation's result by slug; ``"failed"`` when its work
    raised (logged, rolled back, and the next organisation still runs).
    """
    from app.common.dependencies import module_enabled
    from app.modules.owner.models import OwnerProfile

    organisations = (
        db.query(OwnerProfile)
        .filter(OwnerProfile.status == OwnerStatus.ACTIVE.value)
        .order_by(OwnerProfile.created_at, OwnerProfile.id)
        .all()
    )
    results: dict[str, int | str] = {}
    for profile in organisations:
        slug, organisation_id = profile.slug, profile.id
        if module is not None and not module_enabled(db, organisation_id, module):
            continue
        try:
            with tenancy.organisation_scope(organisation_id, db):
                results[slug] = work(profile)
                db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Scheduled work failed for an organisation",
                extra={"organisation_id": str(organisation_id)},
            )
            results[slug] = "failed"
    return results


def total(results: dict[str, int | str]) -> int:
    """The sum of the organisations' numeric results."""
    return sum(value for value in results.values() if isinstance(value, int))
