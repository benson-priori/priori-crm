"""Process-wide cache of each organisation's resolved settings.

Read paths that have no session of their own (PDF and Excel formatting,
``reporting_date()``, email subjects) read settings from here. The cache is
keyed by the owner profile and its ``settings_version``:
``get_current_user`` reads the version on every authenticated request and
reloads the entry when it moved, so a change saved on one worker reaches the
others on their next request, not after a restart.

Loading is read-only (never creates the owner profile), so it is safe inside
the READ ONLY report snapshot transactions.
"""

import logging
import threading
import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.common import tenancy
from app.common.financial import quantize_money
from app.constants.enums import Currency
from app.lib.config import settings
from app.modules.settings.sections import (
    BillingDefaults,
    BrandingSettings,
    ColourSettings,
    CurrencySettings,
    DocumentSettings,
    LocaleSettings,
    MoneySettings,
    PaymentSettings,
    ReportSettings,
    SalesDeskSettings,
    SecuritySettings,
    resolve_section,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedSettings:
    """Every section of one organisation, defaults applied."""

    owner_profile_id: uuid.UUID | None
    version: int
    organisation_name: str
    branding: BrandingSettings
    colours: ColourSettings
    payments: PaymentSettings
    locale: LocaleSettings
    money: MoneySettings
    currencies: CurrencySettings
    documents: DocumentSettings
    reports: ReportSettings
    sales_desk: SalesDeskSettings
    security: SecuritySettings
    organisation_email: str | None = None

    @property
    def display_name(self) -> str:
        return self.branding.display_name or self.organisation_name

    def kes_rate(self, currency: str) -> Decimal:
        """Shillings for one unit; ``ValueError`` for a currency not set up."""
        if currency == Currency.KES:
            return Decimal("1")
        if currency == Currency.USD:
            return self.money.kes_per_usd
        rate = self.currencies.entry(currency).kes_rate
        if rate is None:
            raise ValueError(f"No exchange rate for currency: {currency!r}")
        return rate

    def units_per_usd(self, currency: str) -> Decimal:
        """Units of ``currency`` for one US dollar, through the shilling."""
        if currency == Currency.USD:
            return Decimal("1")
        return self.money.kes_per_usd / self.kes_rate(currency)

    def billing_defaults(self, currency: str) -> BillingDefaults:
        """What a customer's billing profile in ``currency`` starts with."""
        if currency == Currency.KES:
            return self.money.kes_billing
        usd = self.money.usd_billing
        if currency == Currency.USD:
            return usd
        return self.currencies.entry(currency).billing or usd.model_copy(
            update={
                "credit_limit": quantize_money(
                    usd.credit_limit * self.units_per_usd(currency)
                )
            }
        )


# ResolvedSettings fields that hold a registered section of the same key.
_SECTION_FIELDS = (
    "branding",
    "colours",
    "payments",
    "locale",
    "money",
    "currencies",
    "documents",
    "reports",
    "sales_desk",
    "security",
)

_lock = threading.Lock()
_entries: dict[uuid.UUID, ResolvedSettings] = {}


def defaults(owner_profile_id: uuid.UUID | None = None) -> ResolvedSettings:
    """Settings for an organisation that has never saved any."""
    return ResolvedSettings(
        owner_profile_id=owner_profile_id,
        version=0,
        organisation_name=settings.APP_NAME,
        **{key: resolve_section(key, None) for key in _SECTION_FIELDS},
    )


def load(db: Session, owner_profile_id: uuid.UUID | None = None) -> ResolvedSettings:
    """Read an organisation's settings from the database and cache them."""
    from app.modules.owner.models import OwnerProfile
    from app.modules.settings.models import OrganisationSetting

    owner_profile_id = owner_profile_id or tenancy.require_organisation_id(db)
    profile = db.get(OwnerProfile, owner_profile_id)
    if profile is None:
        resolved = defaults(owner_profile_id)
    else:
        stored = {
            row.section: row.value
            for row in db.query(OrganisationSetting).filter(
                OrganisationSetting.owner_profile_id == owner_profile_id
            )
        }
        resolved = ResolvedSettings(
            owner_profile_id=owner_profile_id,
            version=profile.settings_version,
            organisation_name=profile.full_name,
            organisation_email=profile.email,
            **{key: resolve_section(key, stored.get(key)) for key in _SECTION_FIELDS},
        )
    with _lock:
        _entries[owner_profile_id] = resolved
    return resolved


def ensure_current(
    db: Session, version: int | None, owner_profile_id: uuid.UUID | None = None
) -> ResolvedSettings:
    """Return the cached entry, reloading it when ``version`` differs."""
    owner_profile_id = owner_profile_id or tenancy.require_organisation_id(db)
    cached = _entries.get(owner_profile_id)
    if cached is not None and cached.version == (version or 0):
        return cached
    return load(db, owner_profile_id)


def current(owner_profile_id: uuid.UUID | None = None) -> ResolvedSettings:
    """The cached settings, loaded with a short-lived session on a miss.

    For code without a session: the organisation is the one in scope for
    the request or job. Falls back to the defaults if there is none or the
    database cannot be read, so formatting never fails a request and never
    borrows another organisation's settings.
    """
    owner_profile_id = owner_profile_id or tenancy.organisation_id()
    if owner_profile_id is None:
        logger.warning("Organisation settings read with no organisation in scope")
        return defaults()
    cached = _entries.get(owner_profile_id)
    if cached is not None:
        return cached
    try:
        from app.common.database import SessionLocal

        with SessionLocal() as session:
            tenancy.bind(session, owner_profile_id)
            return load(session, owner_profile_id)
    except Exception:
        logger.warning("Organisation settings could not be loaded", exc_info=True)
        return defaults(owner_profile_id)


def invalidate() -> None:
    """Forget every cached entry (after a save, and between tests)."""
    with _lock:
        _entries.clear()
