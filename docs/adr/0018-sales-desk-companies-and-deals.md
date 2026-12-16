# ADR-0018: Sales Desk companies are not customers

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, backend
- **Related:** ADR-0010 (billing profile sync), ADR-0015 (organisations), ADR-0017 (products)

## Context
The Sales Desk used the customer list as its company list. To open a deal, someone first had to register a customer with an email, a phone number and billing profiles, so the books filled with businesses that never bought anything. The redesign separates the two: a company is whoever we sell to, and it becomes a customer when it buys.

## Decision
- `companies` is its own tenant-scoped table (`app/modules/companies`, `/api/v1/sales-desk/companies`). It has an optional, unique link to one customer.
- Deals and onboardings belong to a company. They reach the customer, its billing profiles and its quotes only through the company's link.
- A company's status is worked out on read, never stored: onboarding while one is open, else customer when it is linked or has a won deal, else prospect.
- The rules about a deal's worth and state (probability, weighted value, high value, stalled, overdue, close windows) are written once, as SQL, in `app/modules/deals/rules.py`. The list, the totals, the export, the dashboard and a single deal all read them from there.

## Business logic & rules
- A company name is unique in its organisation, ignoring case and outer spaces. A customer is linked to at most one company.
- Anyone on the Sales Desk can make the first link. Changing or removing one takes an admin or a manager.
- Editing a company does not edit its customer, and a new customer does not get a company by itself.
- A company's currency is fixed once it has a deal; a deal's company and currency are fixed once it has a quote.
- A deal in a currency the customer has no billing profile in gives them one. That needs the currency to be turned on.
- Only an open deal changes stage. A closed deal keeps its stage, probability, company and currency until it is reopened. Closed deals cannot be deleted.
- Losing a deal needs a reason; winning one does not.
- A deal is stalled when nothing was logged on it for more than 14 days. High-value thresholds are a Sales Desk setting per currency.
- Winning a deal starts an onboarding, unless the company has one under way or the deal already had one.
- Totals are in one currency and leave the others out. They are never converted in the pipeline.

## Consequences
- Every existing customer got a linked company in migration `f6b7c8d9e0a1`, so nobody loses sight of their book. Deleted customers got one only when deals or onboardings need it.
- Two customers can share a name, companies cannot: the second gets its customer code added. The migration logs each one.
- Deals from before this change have no expected close date until someone edits them. Their product and seats became their name.
- A customer whose company has work on the Sales Desk cannot be permanently deleted; one whose company is unused can, and the company stays as a prospect.
- `GET /sales-desk/pipeline/overview` and the old companies endpoints are gone. `GET /deals/summary` and `GET /sales-desk/reps` replace what the screens used them for.
