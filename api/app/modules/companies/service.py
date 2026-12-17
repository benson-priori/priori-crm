"""Sales Desk companies: add, change, list, and link to a customer."""

import uuid
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, case, exists, func, or_
from sqlalchemy.orm import Query

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.currencies import require_enabled
from app.common.database import assert_version, lock_rows
from app.common.dependencies import ensure_module_enabled
from app.common.document_service import ServiceBase
from app.common.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reference import ReferenceGenerator
from app.common.search import build_search_clause
from app.constants.enums import (
    CompanyStatus,
    CustomerStatus,
    CustomerType,
    DealStatus,
    Industry,
    ModuleKey,
    SalesQuoteStatus,
)
from app.modules.companies.models import Company
from app.modules.companies.schemas import (
    CompanyCounts,
    CompanyCreate,
    CompanyCustomer,
    CompanyDetailResponse,
    CompanyResponse,
    CompanyUpdate,
    CurrencyTotal,
)
from app.modules.customers.models import Customer, CustomerBillingProfile
from app.modules.deals.models import Deal
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import require_member
from app.modules.onboarding.models import Onboarding
from app.modules.sales_quotes.models import SalesQuote
from app.modules.settings import cache

if TYPE_CHECKING:
    from app.modules.customers.service import CustomerService


#: Business Central country of a company that becomes a customer.
_NEW_CUSTOMER_COUNTRY = "KE"

#: Serialises adding and renaming companies, so a name is taken once.
_NAME_LOCK = "company_name"

_AUDITED = (
    "name",
    "industry",
    "contact",
    "email",
    "phone",
    "city",
    "tenant_domain",
    "currency",
    "owner_id",
    "customer_id",
)


def company_status() -> ColumnElement[str]:
    """Onboarding while one is open, else customer, else prospect."""
    return case(
        (
            exists().where(
                Onboarding.company_id == Company.id,
                Onboarding.completed_at.is_(None),
            ),
            CompanyStatus.ONBOARDING.value,
        ),
        (
            or_(
                Company.customer_id.isnot(None),
                exists().where(
                    Deal.company_id == Company.id,
                    Deal.status == DealStatus.WON.value,
                ),
            ),
            CompanyStatus.CUSTOMER.value,
        ),
        else_=CompanyStatus.PROSPECT.value,
    )


def _from_customer(customer: Customer) -> dict[str, Any]:
    """What a company copies from the customer it already is."""
    contact = f"{customer.first_name or ''} {customer.last_name or ''}".strip()
    return {
        "name": customer.display_name.strip(),
        "industry": customer.industry,
        "contact": contact or None,
        "email": customer.email,
        "phone": customer.phone,
        "city": customer.city,
        "tenant_domain": customer.tenant_domain,
        "currency": customer.primary_currency or customer.currency,
        "owner_id": customer.owner_id,
    }


class CompanyService(ServiceBase):
    """Every read and write of Sales Desk companies."""

    # Write

    def create(self, data: CompanyCreate) -> Company:
        """Add a company, copying what is left out from its customer."""
        values = data.model_dump(exclude_unset=True)
        customer_id = values.pop("customer_id", None)
        if customer_id is not None:
            ensure_module_enabled(
                self._db,
                tenancy.require_organisation_id(self._db),
                ModuleKey.CUSTOMERS,
            )
            customer = self._linkable_customer(customer_id)
            sent = {key: value for key, value in values.items() if value is not None}
            values = {**_from_customer(customer), **sent}
        values["currency"] = (
            values.get("currency") or cache.load(self._db).money.reporting_currency
        )
        require_enabled(self._db, values["currency"])
        if values.get("owner_id") is not None:
            require_member(self._db, values["owner_id"])
        self._ensure_name_is_free(values["name"])

        company = Company(**values, customer_id=customer_id, created_by=self.actor_id)
        self._db.add(company)
        self._db.flush()
        self._audit(company, "created")
        return company

    def update(
        self, company_id: uuid.UUID, data: CompanyUpdate, expected_version: int
    ) -> Company:
        company = self.get_by_id(company_id)
        assert_version(self._db, Company, company_id, expected_version)
        changes = {
            key: value
            for key, value in data.model_dump(exclude_unset=True).items()
            if value != getattr(company, key)
        }
        for required in ("name", "currency"):
            if required in changes and changes[required] is None:
                raise ValidationException(
                    detail=f"A company needs a {required}.",
                    errors=[{"field": required, "message": "Required"}],
                )
        if not changes:
            return company
        if "currency" in changes:
            if self._has_deals(company_id):
                raise BadRequestException(
                    detail="The currency is locked because this company has deals.",
                    field="currency",
                )
            require_enabled(self._db, changes["currency"])
        if changes.get("owner_id") is not None:
            require_member(self._db, changes["owner_id"])
        if "name" in changes:
            self._ensure_name_is_free(changes["name"], ignore=company_id)

        before = self._snapshot(company)
        for key, value in changes.items():
            setattr(company, key, value)
        company.version += 1
        self._db.flush()
        if "owner_id" in changes:
            self._db.refresh(company, ["owner"])
        self._audit(company, "updated", before=before)
        return company

    def link_customer(
        self, company_id: uuid.UUID, customer_id: uuid.UUID | None
    ) -> Company:
        """Say which customer a company is, or that it is none.

        Anyone on the Sales Desk can make the first link. Changing or removing
        one moves where the next quote is billed, so that takes an admin or a
        manager.
        """
        company = self.lock(company_id)
        if company.customer_id == customer_id:
            return company
        if company.customer_id is not None:
            self.require_privileged_actor("change a company's customer")
        if customer_id is not None:
            self._linkable_customer(customer_id)
        self.set_customer(company, customer_id)
        return company

    def set_customer(self, company: Company, customer_id: uuid.UUID | None) -> None:
        """Store the link of a locked company and audit it."""
        before = self._snapshot(company)
        company.customer_id = customer_id
        company.version += 1
        self._db.flush()
        self._db.refresh(company, ["customer"])
        self._audit(
            company,
            "customer_linked" if customer_id is not None else "customer_unlinked",
            before=before,
        )
        if company.customer is not None:
            self._profiles_for_open_deals(company)

    def ensure_customer(
        self, company_id: uuid.UUID, currency: str
    ) -> CustomerBillingProfile:
        """Make sure Business Central can bill the company in ``currency``.

        A company that is not a customer yet becomes one. The billing profile
        comes back marked as synced, since a quote is about to use it.
        """
        from app.modules.customers.service import CustomerService

        customers = CustomerService(self._db, current_user=self._current_user)
        company = self.lock(company_id)
        if company.customer_id is None:
            customer = self._new_customer(customers, company, currency)
            self.set_customer(company, customer.id)
        elif not company.customer.is_active:
            raise BadRequestException(
                detail=f"{company.name} is an inactive customer.", field="company_id"
            )
        profile = customers.ensure_billing_profile(company.customer, currency)
        if not profile.synced:
            customers.sync_profile(profile.customer_id, currency)
        return profile

    @staticmethod
    def _new_customer(
        customers: "CustomerService", company: Company, currency: str
    ) -> Customer:
        from app.modules.customers.schemas import CustomerCreate

        first, _, last = (company.contact or "").strip().partition(" ")
        known_industry = company.industry in {industry.value for industry in Industry}
        data = CustomerCreate(
            customer_type=CustomerType.BUSINESS,
            company_name=company.name,
            first_name=first or None,
            last_name=last or None,
            email=company.email,
            phone=company.phone,
            city=company.city,
            country=_NEW_CUSTOMER_COUNTRY,
            industry=Industry(company.industry) if known_industry else None,
            tenant_domain=company.tenant_domain,
            owner_id=company.owner_id,
            currency=currency,
            primary_currency=currency,
        )
        try:
            return customers.create(data)
        except ConflictException as error:
            raise ConflictException(
                detail=f"{error.detail}. If it is the same company, link the two first.",
                field="company_id",
            ) from error

    def _profiles_for_open_deals(self, company: Company) -> None:
        """Give the customer a billing profile in each currency it is sold in."""
        from app.modules.customers.service import CustomerService

        customers = CustomerService(self._db, current_user=self._current_user)
        currencies = (
            self._db.query(Deal.currency)
            .filter(
                Deal.company_id == company.id,
                Deal.status.in_((DealStatus.OPEN.value, DealStatus.PARKED.value)),
            )
            .distinct()
            .order_by(Deal.currency)
        )
        for (currency,) in currencies:
            customers.ensure_billing_profile(company.customer, currency)

    # Read

    def get_by_id(self, company_id: uuid.UUID) -> Company:
        company = self._db.query(Company).filter(Company.id == company_id).first()
        if company is None:
            raise self._missing(company_id)
        return company

    def lock(self, company_id: uuid.UUID) -> Company:
        """The company, locked until the transaction ends."""
        company = next(iter(lock_rows(self._db, Company, company_id)), None)
        if company is None:
            raise self._missing(company_id)
        return company

    @staticmethod
    def _missing(company_id: uuid.UUID) -> NotFoundException:
        return NotFoundException(
            detail=f"Company with ID '{company_id}' not found", resource="company"
        )

    def list_companies(
        self,
        params: PaginationParams,
        *,
        status: CompanyStatus | None = None,
        owner_id: uuid.UUID | None = None,
        search: str | None = None,
        customer_id: uuid.UUID | None = None,
    ) -> PaginatedResponse[CompanyResponse]:
        """Companies by name."""
        query = self._filtered(self._db.query(Company), owner_id, search)
        if status is not None:
            query = query.filter(company_status() == status.value)
        if customer_id is not None:
            query = query.filter(Company.customer_id == customer_id)
        total = query.count() if params.with_total else None
        rows = (
            query.order_by(func.lower(Company.name), Company.id)
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        return PaginatedResponse.create_from_window(
            self.build_responses(rows), params, total=total
        )

    def counts(
        self, owner_id: uuid.UUID | None = None, search: str | None = None
    ) -> CompanyCounts:
        status = company_status()
        rows = self._filtered(
            self._db.query(status, func.count(Company.id)), owner_id, search
        ).group_by(status)
        counts = {row[0]: row[1] for row in rows}
        return CompanyCounts(
            all=sum(counts.values()),
            **{status.value: counts.get(status.value, 0) for status in CompanyStatus},
        )

    @staticmethod
    def _filtered(
        query: Query, owner_id: uuid.UUID | None, search: str | None
    ) -> Query:
        if owner_id is not None:
            query = query.filter(Company.owner_id == owner_id)
        clause = build_search_clause(
            search or "",
            Company.name,
            Company.industry,
            Company.contact,
            Company.email,
            Company.tenant_domain,
        )
        return query if clause is None else query.filter(clause)

    # Responses

    def build_responses(self, companies: Iterable[Company]) -> list[CompanyResponse]:
        companies = list(companies)
        ids = [company.id for company in companies]
        statuses = self._statuses(ids)
        pipelines = self._totals(ids, DealStatus.OPEN)
        return [
            CompanyResponse(
                **self._fields(company),
                status=statuses[company.id],
                open_pipeline=pipelines.get(company.id, []),
            )
            for company in companies
        ]

    def build_detail(self, company: Company) -> CompanyDetailResponse:
        (summary,) = self.build_responses([company])
        count, awaiting = (
            self._db.query(
                func.count(SalesQuote.id),
                func.count(SalesQuote.id).filter(
                    SalesQuote.status == SalesQuoteStatus.SENT.value
                ),
            )
            .join(Deal, Deal.id == SalesQuote.deal_id)
            .filter(Deal.company_id == company.id)
            .one()
        )
        return CompanyDetailResponse(
            **summary.model_dump(),
            won=self._totals([company.id], DealStatus.WON).get(company.id, []),
            currency_locked=self._has_deals(company.id),
            quote_count=count,
            quotes_awaiting_reply=awaiting,
        )

    @staticmethod
    def _fields(company: Company) -> dict[str, Any]:
        derived = {"owner", "customer", "status", "open_pipeline"}
        customer = company.customer
        return {
            **{
                name: getattr(company, name)
                for name in CompanyResponse.model_fields
                if name not in derived
            },
            "owner": PersonResponse.of(company.owner) if company.owner else None,
            "customer": CompanyCustomer(
                id=customer.id,
                customer_code=customer.customer_code,
                name=customer.display_name,
                status=customer.status,
            )
            if customer
            else None,
        }

    def _statuses(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        rows = self._db.query(Company.id, company_status()).filter(Company.id.in_(ids))
        return {row[0]: row[1] for row in rows}

    def _totals(
        self, ids: list[uuid.UUID], status: DealStatus
    ) -> dict[uuid.UUID, list[CurrencyTotal]]:
        """Deals with ``status`` added up per company and currency."""
        rows = (
            self._db.query(
                Deal.company_id,
                Deal.currency,
                func.sum(Deal.value),
                func.count(Deal.id),
            )
            .filter(Deal.company_id.in_(ids), Deal.status == status.value)
            .group_by(Deal.company_id, Deal.currency)
            .order_by(Deal.currency)
        )
        totals: dict[uuid.UUID, list[CurrencyTotal]] = {}
        for company_id, currency, value, count in rows:
            totals.setdefault(company_id, []).append(
                CurrencyTotal(currency=currency, value=value, deal_count=count)
            )
        return totals

    # Rules

    def _has_deals(self, company_id: uuid.UUID) -> bool:
        return (
            self._db.query(Deal.id).filter(Deal.company_id == company_id).first()
            is not None
        )

    def _ensure_name_is_free(self, name: str, ignore: uuid.UUID | None = None) -> None:
        ReferenceGenerator(self._db).lock(_NAME_LOCK)
        taken = self._db.query(Company.id).filter(
            func.lower(Company.name) == func.lower(name)
        )
        if ignore is not None:
            taken = taken.filter(Company.id != ignore)
        if taken.first() is not None:
            raise ConflictException(
                detail=f"A company called '{name}' already exists", field="name"
            )

    def _linkable_customer(self, customer_id: uuid.UUID) -> Customer:
        """A customer no company is linked to yet, locked."""
        customer = next(iter(lock_rows(self._db, Customer, customer_id)), None)
        if customer is None or customer.status == CustomerStatus.DELETED:
            raise NotFoundException(
                detail=f"Customer with ID '{customer_id}' not found",
                resource="customer",
            )
        linked = (
            self._db.query(Company.name)
            .filter(Company.customer_id == customer_id)
            .scalar()
        )
        if linked is not None:
            raise ConflictException(
                detail=f"{customer.display_name} is already linked to '{linked}'",
                field="customer_id",
            )
        return customer

    # Audit

    @staticmethod
    def _snapshot(company: Company) -> dict[str, Any]:
        values = {name: getattr(company, name) for name in _AUDITED}
        return {
            name: str(value) if isinstance(value, uuid.UUID) else value
            for name, value in values.items()
        }

    def _audit(
        self, company: Company, action: str, *, before: dict[str, Any] | None = None
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="company",
            entity_id=company.id,
            action=action,
            before=before,
            after=self._snapshot(company),
        )
