# ADR-0019: Sales Desk quotes are separate from Business Central quotes

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, backend
- **Related:** ADR-0010 (billing profile sync), ADR-0017 (products), ADR-0018 (companies and deals)

## Context
Quoting a deal used to create a Business Central quote at once. That needed a customer with billing profiles, and filled the accounts with offers nobody had accepted. It also mixed two kinds of price: the Sales Desk talks about licences per user per month and what they come to in a year, before tax, while an accounting document has lines, tax and a total due.

## Decision
- `sales_quotes` and `sales_quote_lines` are their own tenant-scoped tables (`app/modules/sales_quotes`, `/api/v1/sales-desk/quotes`). A quote belongs to a deal and reaches the company through it.
- `app/modules/sales_quotes/pricing.py` is the only place that works out what a quote costs. The preview and the save both use it.
- Syncing an accepted quote creates a draft through `QuoteService.create`, so numbers, tax, totals and currency checks are the ones every quote has.
- It replaces `POST /deals/{id}/quotes` and its preview.

## Business logic & rules
- Seats are priced per user per month and quoted for a year, also when billed monthly. Annual billing takes the organisation's discount off; a line's own discount comes on top. A service is charged once. The unit price is rounded first and totals follow from it. Totals leave out tax.
- Prices, the annual discount and the totals are stored when a draft is saved. A later price change does not alter a quote. Saving a draft again, or duplicating a quote, uses today's prices.
- A new line needs an active product. A product that was switched off later stays usable on the quotes that had it.
- draft → sent → accepted or declined; accepted → synced. Only a draft is edited or deleted. Expired is worked out for a draft or sent quote past its date; a late yes can still be recorded, but an expired draft needs a new date before it is sent.
- The first quote moves a deal from Activation or Qualification to Proposal & Quote. An accepted one moves an open deal to Negotiation. Unless told not to, saving makes the deal worth the quote's annual total, if both are in one currency.
- Numbers come from the sequence of the Business Central quotes, so the two never share one.
- Syncing locks the quote. One that is synced already is returned as it is, and unique constraints back that up.
- A company that is not a customer becomes one, in the quote's currency. If a customer with its name or email exists, the sync is refused until the two are linked.
- A linked customer gets a billing profile in the quote's currency when they have none, and the draft is in that currency. The customer's own currency stays. The profile is marked as synced.
- Tax on the draft's lines follows the billing profile. Lines given away for free are left out.
- Deleting the Business Central draft makes the Sales Desk quote accepted again.

## Consequences
- Quotes made on deals before this stay Business Central quotes, unchanged, and are still shown on their deal.
- Syncing needs the customers and quotes modules; writing quotes does not.
- An invoice must be in its customer's own currency, because a customer's balance and statement are kept in one. So a synced quote in another currency can be sent and approved, but not yet converted to an invoice.
