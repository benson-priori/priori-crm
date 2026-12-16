# ADR-0020: Onboarding, planned deals and the Sales Desk dashboard

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, backend
- **Related:** ADR-0016 (organisation settings), ADR-0018 (companies and deals)

## Context
Onboarding was one checklist per won deal, with no owner and no dates. Prospects to contact later were free text, in dollars, and knew nothing of parked deals. The dashboard converted every deal to one currency with a fixed rate, and measured reps against quarterly dollar targets.

## Decision
- An onboarding belongs to a company (`app/modules/onboarding`, `/api/v1/onboardings`), with an owner, a start, a go-live date and notes. A won deal is optional.
- `nurture_prospects` becomes `planned_deals` (`app/modules/nurture`, `/api/v1/nurture`). Each has a company and its currency. A parked deal has one too, so one list shows everything that waits.
- The dashboard is in one currency. Deals in another are left out and counted.
- Quotas are yearly, per currency, in the Sales Desk settings.

## Business logic & rules
- Winning a deal starts an onboarding if the company has none under way. A company has one at a time. The tasks are copied from the settings and can then be changed on the onboarding.
- A task is open, waiting on the customer, or done. Ticking it off ends the waiting. An onboarding is completed by hand, once no task is open, and is read-only until it is reopened. The company's status follows from it.
- A planned deal that holds a parked deal shares its title, owner, value and date. Parking, resuming and changing the deal keep the two the same.
- Moving a planned deal opens a deal at Activation, or resumes the parked one, and can be done once. It also needs the deals module. The planned deal stays in the list as moved, and cannot be deleted.
- Deleting the deal a planned one became puts the planned one back on the list. If it only held a parked deal, it goes too.
- Due means the engage date is today or past, in the organisation's time zone; due soon is within 14 days.
- Dashboard periods are the month, the financial quarter, the financial year or the last 12 months. A quota counts for the share of the year the period covers. Bookings always show 12 months. Parked deals are in no pipeline figure.
- What a deal is worth, when it closed and when it has stalled come from `app/modules/deals/rules.py`, which the pipeline uses too.

## Consequences
- Prospects were matched to a company by name, or got a new one in dollars. A contact the company did not have is kept in the reason for waiting.
- Quarterly dollar targets became yearly dollar quotas, four times as high. Other currencies have none until someone enters them.
- Nothing on the dashboard adds up all currencies. A total of everything would need a stated rate, as the accounting reports have.
