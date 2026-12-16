"""The catalogue (the module's named interface file): how the rest of the application reads products.

Quotes, invoices, the deal desk, nurture and the price list depend on
products only through these functions, never on the model or the service, so
the products module stays free of them and a change to how products are
stored reaches one file. Every function takes the request's session; the
organisation filter is automatic (``Product`` is tenant-scoped), so each
answers for the organisation in scope.
"""

import uuid
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Query, Session

from app.common.exceptions import BadRequestException
from app.constants.enums import ProductStatus
from app.modules.products.models import Product


def _active(db: Session) -> Query[Product]:
    return db.query(Product).filter(Product.status == ProductStatus.ACTIVE)


def active_products(db: Session) -> list[Product]:
    """The products that can be quoted, in catalogue order."""
    return _active(db).order_by(*Product.catalogue_order()).all()


def find_active(
    db: Session,
    *,
    product_id: uuid.UUID | None = None,
    name: str | None = None,
) -> Product | None:
    """An active product by id, or else by name (ignoring case and spaces).

    An id always wins: when one is given and names no active product the
    answer is None, even if the name would match another product.
    """
    if product_id is not None:
        return _active(db).filter(Product.id == product_id).first()
    key = (name or "").strip()
    if not key:
        return None
    return (
        _active(db)
        .filter(func.lower(func.btrim(Product.name)) == func.lower(key))
        .first()
    )


def first_active_name(db: Session) -> str | None:
    """The name of the first active product, or None for an empty catalogue."""
    return (
        db.query(Product.name)
        .filter(Product.status == ProductStatus.ACTIVE)
        .order_by(*Product.catalogue_order())
        .limit(1)
        .scalar()
    )


def list_prices(
    db: Session, products: Iterable[Product]
) -> Iterator[tuple[Product, dict[str, Decimal]]]:
    """Each product with its list price in every currency that is turned on."""
    from app.modules.settings import cache

    resolved = cache.load(db)
    rates = {
        currency: resolved.units_per_usd(currency)
        for currency in resolved.currencies.enabled_codes
    }
    for product in products:
        yield (
            product,
            {
                currency: product.price_in(currency, rate)
                for currency, rate in rates.items()
            },
        )


def require_known_ids(db: Session, ids: Iterable[uuid.UUID | None]) -> None:
    """Refuse ids that name no product of this organisation.

    Existence is all that is checked: a line may keep pointing at a product
    that has since been deactivated. (The composite foreign key on the line
    tables is the database's own answer to the same question.)
    """
    wanted = {product_id for product_id in ids if product_id is not None}
    if not wanted:
        return
    found = {
        row[0] for row in db.query(Product.id).filter(Product.id.in_(wanted)).all()
    }
    unknown = sorted(str(product_id) for product_id in wanted - found)
    if unknown:
        raise BadRequestException(
            detail=f"Unknown product: {', '.join(unknown)}",
            field="line_items",
        )


def attach_product_ids(
    db: Session, built: list[dict[str, Any]], requested: Sequence[Any]
) -> None:
    """Record on built line dicts which product each request line named.

    ``requested`` are the lines the client sent (models or dicts), in the
    same order as ``built``; ``built`` are the dicts the shared line builder
    made from them, which knows nothing of products. Every named product
    must exist in this organisation. A line that names none gets
    ``product_id = None`` (a free-text line).
    """
    ids = [
        line.get("product_id")
        if isinstance(line, dict)
        else getattr(line, "product_id", None)
        for line in requested
    ]
    require_known_ids(db, ids)
    for item, product_id in zip(built, ids, strict=True):
        item["product_id"] = product_id
