# ADR-0017: Products are a tenant-scoped module

- **Status:** Accepted
- **Date:** 2026-10-01
- **Deciders:** Product owner, backend
- **Related:** ADR-0011 (module entitlements), ADR-0016 (organisation settings), `docs/plans/organisation-settings-preferences-switcher.md`, branch `feature/products`

## Context
The price catalogue began as a constant, `DEFAULT_PRODUCT_CATALOG`: the eight Microsoft 365 SKUs of the Sales Desk design export. Every organisation priced from it. The settings work then briefly stored a catalogue as an organisation setting, which made it editable but left it a JSON blob: no ids, no ordering rules, no way for a quote line to say which product it came from, and nothing to stop a product disappearing from under a document.

Products also had no home of their own: the quote builder, the price list and nurture's default product each read the catalogue their own way.

## Decision
Products are a first-class, tenant-scoped module (`app/modules/products`, `/api/v1/products`), not an organisation setting.

- One table, `products`, owned by an organisation (`TenantScoped`, row-level security like every tenant table).
- The list price is stored in US dollars (`usd_price`). Another currency uses the fixed price the organisation set for it (`product_prices`), or else is converted when a price is needed, at the organisation's rate; no converted amount is ever stored.
- A product is a `seat` (per user per month) or a `service` (one-off, per unit), and has a free-text `category`. Updated 2026-12-16 for the Sales Desk redesign; until then every product was a seat and no price could be fixed.
- Quote and invoice lines carry an optional `product_id` and keep their own name, description and price. A product change never alters a document.
- Other modules read products only through the module's named interface file, `app/modules/products/catalogue.py`; `products` imports none of them.
- The annual billing discount is a Sales Desk billing policy, not a product property: it stays in `SalesDeskSettings`.

## What it does today
- `products/models.py`: `Product` (name, description, category, kind, USD price, fixed prices, status, 1-based position, version) with the lifecycle and pricing behaviour on the entity (`price_in`, derived year and 10-seat ARR).
- `products/service.py`: `ProductService` (vendors-style `StateMachineMixin`, optimistic locking, one audit row per change). Create and reorder are serialised per organisation with an advisory transaction lock.
- `products/router.py`: reads for any member; writes (create, update, activate, deactivate, order, delete) for admins and managers, gated at the route with `require_privileged()`.
- `products/catalogue.py`: `active_products`, `list_prices`, `find_active`, `first_active_name`, `require_known_ids`, `attach_product_ids`.
- Consumers: `owner/service.py::sales_pricing_settings` (price list), `deals/quotes_integration.py` (deal-desk pricing, by id first, then by name, among active products), `nurture/service.py::_default_engage_product`, and quotes/invoices (`product_id` on lines; quote-to-invoice and invoice duplication copy it).
- Migration `8e9f0a1b2c3d`: creates the table, adds `product_id` to `quote_line_items` and `invoice_line_items`, seeds every existing organisation, and tidies the settings sections.

## Business logic & rules
- A name is unique per organisation ignoring case and surrounding spaces, whatever the status (`uq_products_owner_name` on `lower(btrim(name))`): an inactive product keeps its name and is reactivated rather than recreated.
- Status is active or inactive only; moving to the state a product is already in is rejected (ADR-0002). Inactive products cannot be picked for new deal-desk quotes but stay on the documents that carry them.
- Delete is a hard delete. The line foreign keys are `ON DELETE RESTRICT`, so a product some line uses cannot be deleted; the API answers 409 and suggests deactivating.
- The line foreign keys are composite, `(owner_profile_id, product_id) -> products(owner_profile_id, id)`: a line cannot point at another organisation's product, whatever the application does.
- An organisation holds at most 100 products; the catalogue order is `position` (1..n), set as a whole through `PUT /products/order`.
- Money is derived on the server (`usd_per_seat_year`, `usd_ten_seat_arr`, both null for a service, and `price_list`); clients never compute it.

## Consequences
- Each organisation owns its catalogue. Existing organisations get one from the migration (a catalogue stored in settings if there was one, else the eight design SKUs). Organisations created afterwards start with an empty catalogue: the design catalogue is Priori's and must not leak into other tenants. The deal desk then has nothing to quote until products are added, and nurture's default product falls back to "Subscription".
- The migration copies a stored settings `catalogue` and removes the stale keys in the same release. That is not an expand/contract exception in practice: `organisation_settings` does not exist on `develop` or in production (it arrives with the settings branch, which ships together with this module), so the stale keys can only exist on development databases.
- The composite foreign key needs `uq_products_owner_id` and an organisation-matching line row; the price is a tiny partial index per line table.
- The web document editor carries `productId` on each line: it loads the line's `product_id` and sends it back on save, so editing a quote or invoice keeps the link. Update replaces the lines wholesale, so any client that omits `productId` unlinks the line (a test pins this); the link, and the delete protection it gives, survive only for clients that send it back.
- Downgrading drops the table: catalogue edits are lost by design, because the previous revision prices the seed constant.
- Every product has a dollar price, even one mostly sold in shillings. A new dollar price moves the converted prices but not the fixed ones.
- Tests that price quotes seed the design catalogue through a fixture; the constant no longer exists in `app/`.

## Improvements
- A "where used" view, if wanted, is a quotes/invoices filter on `product_id`; there is no reference counting.
- Catalogue changes could join the Settings History feed; not adopted now.

## Resilience & <1s response rules
- The catalogue is at most 100 rows: list and counts are single indexed queries (`ix_products_owner_status_position`), with no trigram or full-text index.
- Create and reorder take a per-organisation advisory lock so two writers cannot pick the same position or break the cap; reorder locks the organisation's rows in id order and is one transaction.
- Every mutation flushes inside a savepoint, so a rejected write (duplicate name, referenced delete) leaves the request's transaction usable and answers 409, never 500.
