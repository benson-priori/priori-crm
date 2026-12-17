"""Product business logic: the organisation's catalogue.

Atomicity: every mutating method flushes only; the request-scoped commit is
owned by ``CommitOnSuccessRoute`` (``app/common/routing.py``). Each mutation
locks what it changes (the product row, or the whole catalogue for create and
reorder), bumps ``version`` and writes one ``audit_events`` row in the same
transaction.

The database is the backstop for every rule that matters (name uniqueness,
value ranges, deleting a referenced product, a line pointing at another
organisation's product); the checks here exist to answer with a friendly
error first.
"""

import logging
import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import ColumnElement, func, text
from sqlalchemy.exc import IntegrityError

from app.common import tenancy
from app.common.audit import record_audit_event, status_value
from app.common.currencies import require_enabled
from app.common.database import assert_version
from app.common.document_service import ServiceBase, StateMachineMixin
from app.common.exceptions import ConflictException, NotFoundException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reference import organisation_scope_key
from app.common.search import build_search_clause
from app.common.statistics import status_counts
from app.constants.enums import ProductStatus
from app.modules.products import catalogue
from app.modules.products.models import MAX_PRODUCTS, Product, ProductPrice
from app.modules.products.schemas import (
    ProductCreate,
    ProductFilterParams,
    ProductListPrice,
    ProductResponse,
    ProductStatusCounts,
    ProductUpdate,
)
from app.modules.settings import cache

logger = logging.getLogger(__name__)

#: PostgreSQL's codes for deleting a row something refers to: foreign key
#: violation, and restrict violation (from version 18).
_STILL_REFERENCED = ("23503", "23001")
#: Name of the unique index behind the "name is taken" answer.
_NAME_INDEX = "uq_products_owner_name"


class ProductService(StateMachineMixin, ServiceBase):
    """Service layer for the product catalogue.

    Status changes go through the shared ``StateMachineMixin._transition``
    (as vendors do): an illegal move, including activating an active product,
    is a 400, never a silent success.
    """

    _document_noun = "product"

    ALLOWED_TRANSITIONS: ClassVar[dict[ProductStatus, list[ProductStatus]]] = {
        ProductStatus.ACTIVE: [ProductStatus.INACTIVE],
        ProductStatus.INACTIVE: [ProductStatus.ACTIVE],
    }

    # Helpers

    def _get_or_404(
        self, product_id: uuid.UUID, *, for_update: bool = False
    ) -> Product:
        query = self._db.query(Product).filter(Product.id == product_id)
        if for_update:
            query = query.with_for_update()
        product = query.first()
        if product is None:
            raise NotFoundException(
                detail=f"Product with ID '{product_id}' not found",
                resource="product",
            )
        return product

    def _lock_catalogue(self) -> None:
        """Serialise the writers that read the whole catalogue (the next
        position, the cap, the order): a transaction-scoped advisory lock
        per organisation, released at commit or rollback."""
        key = organisation_scope_key(
            tenancy.require_organisation_id(self._db), "products"
        )
        self._db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key}
        )

    def _ensure_name_free(
        self, name: str, *, excluding: uuid.UUID | None = None
    ) -> None:
        """Refuse a name another product already has (ignoring case and spaces)."""
        query = self._db.query(Product.id).filter(
            func.lower(func.btrim(Product.name)) == func.lower(func.btrim(name))
        )
        if excluding is not None:
            query = query.filter(Product.id != excluding)
        if query.first() is not None:
            raise ConflictException(
                detail=f"A product named '{name}' already exists.",
                field="name",
            )

    def _flush(self) -> None:
        """Flush inside a SAVEPOINT so a rejected write leaves the session
        usable, and answer a unique-name race with the same 409 as the
        up-front check."""
        try:
            with self._db.begin_nested():
                self._db.flush()
        except IntegrityError as exc:
            if _NAME_INDEX in str(exc.orig):
                raise ConflictException(
                    detail="A product with this name already exists.",
                    field="name",
                ) from exc
            raise ConflictException(
                "Product data violates database constraints."
            ) from exc

    def _set_prices(self, product: Product, wanted: dict[str, Decimal]) -> None:
        """Make ``wanted`` the product's fixed prices.

        A new one must be in a currency that is on. One in a currency that was
        turned off is not shown to anybody, so leaving it out keeps it.
        """
        shown = cache.load(self._db).currencies.enabled_codes
        current = {price.currency: price for price in product.prices}
        for currency in sorted(wanted.keys() - current.keys()):
            require_enabled(self._db, currency, field="prices")
            product.prices.append(
                ProductPrice(currency=currency, price=wanted[currency])
            )
        for currency, row in current.items():
            if currency in wanted:
                row.price = wanted[currency]
            elif currency in shown:
                product.prices.remove(row)

    @staticmethod
    def _snapshot(product: Product) -> dict[str, Any]:
        """The audited state of a product (decimals travel as strings)."""
        return {
            "name": product.name,
            "description": product.description,
            "category": product.category,
            "kind": status_value(product.kind),
            "usd_price": str(product.usd_price),
            "prices": {
                currency: str(price)
                for currency, price in sorted(product.fixed_prices.items())
            },
            "status": status_value(product.status),
            "position": product.position,
            "version": product.version,
        }

    def _audit(
        self,
        product: Product,
        action: str,
        *,
        before: dict[str, Any] | None = None,
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="product",
            entity_id=product.id,
            action=action,
            before=before,
            after=self._snapshot(product),
        )

    # Read

    def build_responses(self, products: Iterable[Product]) -> list[ProductResponse]:
        """Products with their list price in every currency that is on."""
        return [
            ProductResponse(
                **{
                    field: getattr(product, field)
                    for field in ProductResponse.model_fields
                    if field != "price_list"
                },
                price_list=[
                    ProductListPrice(
                        currency=currency,
                        price=price,
                        fixed=currency in product.fixed_prices,
                    )
                    for currency, price in prices.items()
                ],
            )
            for product, prices in catalogue.list_prices(self._db, products)
        ]

    def build_response(self, product: Product) -> ProductResponse:
        return self.build_responses([product])[0]

    def get_by_id(self, product_id: uuid.UUID) -> Product:
        """A product of this organisation, or 404."""
        return self._get_or_404(product_id)

    def list_products(
        self, params: PaginationParams, filters: ProductFilterParams
    ) -> PaginatedResponse[ProductResponse]:
        """A page of the catalogue in catalogue order."""
        query = self._db.query(Product)
        if filters.status is not None:
            query = query.filter(Product.status == filters.status)
        query = query.filter(*self._narrowing(filters.search, filters.category))

        total = query.count() if params.with_total else None
        rows = (
            query.order_by(*Product.catalogue_order())
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        return PaginatedResponse.create_from_window(
            rows=self.build_responses(rows),
            params=params,
            total=total,
        )

    def get_status_counts(
        self, search: str | None = None, category: str | None = None
    ) -> ProductStatusCounts:
        """Counts behind the tabs; they follow the other filters, not the tab."""
        counts = status_counts(
            self._db,
            Product.status,
            Product.id,
            *self._narrowing(search, category),
            error_context="product",
        )
        active = counts.get(ProductStatus.ACTIVE, 0)
        inactive = counts.get(ProductStatus.INACTIVE, 0)
        return ProductStatusCounts(
            all=active + inactive,
            active=active,
            inactive=inactive,
            categories=[
                row[0]
                for row in self._db.query(Product.category)
                .distinct()
                .order_by(Product.category)
            ],
        )

    @staticmethod
    def _narrowing(
        search: str | None, category: str | None
    ) -> list[ColumnElement[bool]]:
        """The search box and the category, for the list and its counts."""
        clauses = []
        if category:
            clauses.append(Product.category == category)
        clause = build_search_clause(search or "", Product.name, Product.description)
        if clause is not None:
            clauses.append(clause)
        return clauses

    # Write

    def create(self, data: ProductCreate) -> Product:
        """Append an active product to the end of the catalogue."""
        self._lock_catalogue()

        if (self._db.query(func.count(Product.id)).scalar() or 0) >= MAX_PRODUCTS:
            raise ConflictException(
                detail=(
                    f"The catalogue is full: an organisation can have at most "
                    f"{MAX_PRODUCTS} products. Delete one first."
                )
            )
        self._ensure_name_free(data.name)

        last_position = self._db.query(func.max(Product.position)).scalar() or 0
        product = Product(
            name=data.name,
            description=data.description,
            category=data.category,
            kind=data.kind,
            usd_price=data.usd_price,
            status=ProductStatus.ACTIVE,
            position=last_position + 1,
            version=1,
            created_by=self._actor_id,
        )
        self._set_prices(product, {row.currency: row.price for row in data.prices})
        self._db.add(product)
        self._flush()
        self._audit(product, "created")

        logger.info(
            "Created product",
            extra={"product_id": str(product.id), "position": product.position},
        )
        return product

    def update(
        self,
        product_id: uuid.UUID,
        data: ProductUpdate,
        expected_version: int,
    ) -> Product:
        """Change the fields sent. Nothing changes (no new version, no audit
        row) when they already hold the values sent."""
        product = self._get_or_404(product_id, for_update=True)
        assert_version(self._db, Product, product_id, expected_version)

        sent = data.model_dump(exclude_unset=True, exclude={"prices"})
        changes = {
            field: value
            for field, value in sent.items()
            if getattr(product, field) != value
        }
        prices = (
            {row.currency: row.price for row in data.prices}
            if data.prices is not None
            else product.fixed_prices
        )
        if not changes and prices == product.fixed_prices:
            return product
        if "name" in changes:
            self._ensure_name_free(changes["name"], excluding=product.id)

        before = self._snapshot(product)
        for field, value in changes.items():
            setattr(product, field, value)
        self._set_prices(product, prices)
        product.updated_by = self._actor_id
        product.version += 1
        self._flush()
        self._audit(product, "updated", before=before)

        logger.info(
            "Updated product",
            extra={
                "product_id": str(product.id),
                "updated_fields": sorted(changes),
                "new_version": product.version,
            },
        )
        return product

    def activate(self, product_id: uuid.UUID) -> Product:
        """Make an inactive product available for new quotes again."""
        return self._change_status(product_id, ProductStatus.ACTIVE, "activated")

    def deactivate(self, product_id: uuid.UUID) -> Product:
        """Stop offering a product on new quotes; documents keep it."""
        return self._change_status(product_id, ProductStatus.INACTIVE, "deactivated")

    def _change_status(
        self, product_id: uuid.UUID, new_status: ProductStatus, action: str
    ) -> Product:
        product = self._get_or_404(product_id, for_update=True)
        before = self._snapshot(product)
        self._transition(product, new_status)
        product.updated_by = self._actor_id
        self._flush()
        self._audit(product, action, before=before)
        return product

    def reorder(self, product_ids: list[uuid.UUID]) -> list[Product]:
        """Set the catalogue order in one transaction.

        ``product_ids`` must be exactly the organisation's products, each
        once; otherwise the list changed under the client (409). Positions
        become 1..n, and only the products that moved get a new version and
        an audit row.
        """
        self._lock_catalogue()
        products = {
            product.id: product
            for product in self._db.query(Product)
            .order_by(Product.id)
            .with_for_update()
            .all()
        }
        if len(product_ids) != len(set(product_ids)) or set(product_ids) != set(
            products
        ):
            raise ConflictException(
                detail=("The product list has changed. Reload it and try again.")
            )

        moved: list[tuple[Product, dict[str, Any]]] = []
        for position, product_id in enumerate(product_ids, start=1):
            product = products[product_id]
            if product.position == position:
                continue
            before = self._snapshot(product)
            product.position = position
            product.updated_by = self._actor_id
            product.version += 1
            moved.append((product, before))
        self._flush()
        for product, before in moved:
            self._audit(product, "reordered", before=before)
        return [products[product_id] for product_id in product_ids]

    def delete(self, product_id: uuid.UUID) -> None:
        """Delete a product nothing refers to.

        A product some quote or invoice line points at is refused by the
        database (foreign key RESTRICT); that is a 409 asking for it to be
        deactivated instead.
        """
        product = self._get_or_404(product_id, for_update=True)
        before = self._snapshot(product)
        try:
            with self._db.begin_nested():
                self._db.delete(product)
                self._db.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "pgcode", None) not in _STILL_REFERENCED:
                raise
            raise ConflictException(
                detail=(
                    "This product is used on quotes or invoices and cannot be "
                    "deleted. Deactivate it instead."
                )
            ) from exc
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="product",
            entity_id=product_id,
            action="hard_deleted",
            before=before,
        )

        logger.warning("Deleted product", extra={"product_id": str(product_id)})
