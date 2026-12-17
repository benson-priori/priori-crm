"""Import every ORM model so ``Base.metadata`` is complete.

SQLAlchemy resolves ``relationship()`` targets and foreign keys by name, so
every model module must be imported before the first mapper is configured or
the schema is read. Two entry points need the whole set: the application
(``app.main``) and Alembic (``alembic/env.py``, whose metadata drives
autogenerate and ``compare_metadata``). They both import this module, so a
new model is registered in one place.

Order: parent tables first, then children that reference them.
"""

import importlib

MODEL_MODULES: tuple[str, ...] = (
    "app.common.audit",
    "app.common.email_outbox",
    "app.common.reference_sequence",
    "app.common.reference_triggers",
    "app.modules.auth.models",
    "app.modules.companies.models",
    "app.modules.customers.models",
    "app.modules.deals.models",
    "app.modules.expenses.models",
    "app.modules.invoices.models",
    "app.modules.members.models",
    "app.modules.nurture.models",
    "app.modules.onboarding.models",
    "app.modules.owner.models",
    "app.modules.products.models",
    "app.modules.purchase_orders.models",
    "app.modules.quotes.models",
    "app.modules.sales_quotes.models",
    "app.modules.settings.models",
    "app.modules.vendors.models",
)

for _module in MODEL_MODULES:
    importlib.import_module(_module)
