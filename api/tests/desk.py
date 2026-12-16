"""Sales Desk records for tests, made through the services."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from app.common import tenancy
from app.common.reporting_time import reporting_date
from app.constants.enums import CustomerType
from app.modules.auth.models import User
from app.modules.companies.models import Company
from app.modules.companies.schemas import CompanyCreate
from app.modules.companies.service import CompanyService
from app.modules.customers.models import Customer
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import CustomerService
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealCreate
from app.modules.deals.service import DealService
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import OwnerProfile
from app.modules.products.models import Product
from app.modules.quotes.models import Quote
from app.modules.sales_quotes.models import SalesQuote
from app.modules.sales_quotes.schemas import SalesQuoteCreate
from app.modules.sales_quotes.service import SalesQuoteService
from app.modules.settings.service import SettingsService


def make_person(db, first="Tabitha", last="Kimani", role="member") -> User:
    user = User(
        email=f"{uuid4().hex[:10]}@sales.test",
        password_hash="not-a-real-hash",
        first_name=first,
        last_name=last,
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def save_settings(db, section: str, **value) -> None:
    """Save one settings section as an admin (camelCase, like the API)."""
    admin = make_person(db, role="admin")
    SettingsService(db, current_user=admin).save_section(section, value)
    db.flush()


def join(db, user: User, organisation: OwnerProfile, role: str = "admin") -> None:
    """Make someone a member of another organisation too."""
    with tenancy.organisation_scope(organisation.id, db):
        db.add(
            OrganisationMembership(
                owner_profile_id=organisation.id,
                user_id=user.id,
                role=role,
                status="active",
            )
        )
        db.commit()


def make_customer(db, name="Baraka Logistics", **values) -> Customer:
    return CustomerService(db).create(
        CustomerCreate(
            **{
                "customer_type": CustomerType.BUSINESS,
                "company_name": name,
                "first_name": "Alice",
                "last_name": "Wanjiru",
                "email": f"{uuid4().hex[:10]}@baraka.co.ke",
                "phone": "+254720114220",
                "country": "KE",
                **values,
            }
        )
    )


def make_company(db, name="Savanna Tours", **values) -> Company:
    """A prospect, or with ``customer_id`` a company that is a customer."""
    if "customer_id" not in values:
        values = {"name": name, "currency": "USD", **values}
    return CompanyService(db).create(CompanyCreate(**values))


def company_of(db, customer: Customer) -> Company:
    """The customer's company, added when it has none yet."""
    return db.query(Company).filter(
        Company.customer_id == customer.id
    ).first() or make_company(db, customer_id=customer.id)


def make_deal(db, owner: User, company: Company | Customer, **values) -> Deal:
    """An open deal, with a company or with the company of a customer."""
    if isinstance(company, Customer):
        company = company_of(db, company)
    return DealService(db, current_user=owner).create(
        DealCreate(
            **{
                "company_id": company.id,
                "owner_id": owner.id,
                "name": "Business Premium rollout",
                "value": Decimal("11880.00"),
                "currency": "USD",
                "expected_close": reporting_date() + timedelta(days=45),
                **values,
            }
        ),
        user_id=owner.id,
    )


def make_sales_quote(db, user: User, deal: Deal, *lines, **values) -> SalesQuote:
    """A draft on a deal. Each line is (product name, quantity, other fields)."""
    ids = dict(db.query(Product.name, Product.id))
    return SalesQuoteService(db, current_user=user).create(
        SalesQuoteCreate(
            deal_id=deal.id,
            lines=[
                {"product_id": ids[name], "quantity": quantity, **dict(*extra)}
                for name, quantity, *extra in lines
            ],
            **values,
        )
    )


def make_synced_quote(db, user: User, deal: Deal, *lines, **values) -> Quote:
    """The Business Central draft of a quote the customer accepted."""
    quote = make_sales_quote(db, user, deal, *lines, **values)
    service = SalesQuoteService(db, current_user=user)
    service.mark_sent(quote.id)
    service.accept(quote.id)
    return service.sync(quote.id).synced_quote
