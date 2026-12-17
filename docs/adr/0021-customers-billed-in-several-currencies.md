# ADR-0021: A customer can be billed in several currencies

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, backend
- **Related:** ADR-0002 (documents), ADR-0010 (billing profiles); replaces the last consequence of ADR-0019

## Context
A customer had one currency, and their balance and statement were kept in it. Sales Desk quotes sync in the deal's currency, so a synced quote in another one could be sent and approved but never invoiced.

## Decision
- An invoice or a Business Central quote can be in any currency its customer has a billing profile in. Left out, it is the customer's own.
- What a customer owes is worked out per currency from their issued invoices (`app/modules/customers/billing.py`). Only the balance in their own currency is also stored, in `customers.balance`, as before.
- A statement has a section per currency, in one document.

## Business logic & rules
- Amounts in different currencies are never added up or converted. Credit in one currency does not settle another.
- A billing profile in a new currency still comes from using it for the customer or one of their deals; an invoice does not make one. A currency that is switched off takes no new document.
- An invoice made from a quote, or duplicated, falls due on the terms of the billing profile in its currency.
- A document's currency is fixed once it is made. It changes only with its customer, and a Sales Desk quote can move between its customer's profiles.
- The customer's own currency cannot change once they have documents.
- "Owing", deactivating and deleting look at every currency.
- A statement can be narrowed to one currency (`?currency=USD`), and so can its PDF, Excel file and email. It is then another document, so its number ends with the currency: `SOA-0001-20261202-USD`.
- A statement leaves out a currency with no activity in the period and nothing owed or in credit. If that is all of them, it has one empty section in the customer's own.

## Consequences
- `GET /customers/{id}` returns `financial_summaries`, a list, instead of `financial_summary`. The customer list has `balances` beside `balance`. Statement figures moved into `sections`.
- `customers.balance` used to add up every currency. The migration recomputes it for customers with an issued invoice in another one.
- Vendors still have one currency. Those from before that rule may still owe or have expenses in another one: what is owed to them is given per currency (`balances`), and their statement, PDF, Excel file and email take the same `?currency=`. Left out, it is the vendor's own, and only another currency is added to the number: `VST-0001-20261202-KES`.
