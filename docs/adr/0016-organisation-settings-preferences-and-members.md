# ADR-0016: Organisation settings, personal preferences and members

- **Status:** Accepted (refreshed 2026-10-02 to match the code)
- **Date:** 2026-09-28
- **Deciders:** Backend + frontend team
- **Related:** ADR-0004 (auth), ADR-0006 (<1s budget), ADR-0009 (internal names stay), ADR-0011 (platform operator), ADR-0015 (tenancy), ADR-0017 (products), `docs/plans/organisation-settings-preferences-switcher.md`

## Context
Business Central was configured by constants and environment variables: the
reporting time zone (`REPORTING_TIMEZONE`), the brand colours (Tailwind tokens
and `_PRIORI_*` PDF constants), the currency labels and date formats
(`formatCurrency`, `pdf.py`, `excel.py`), the app name (`APP_NAME`), the
exchange rates, product catalogue, annual discount and new-customer billing
defaults (`settings_defaults.py`) and the 30-day document terms. Nobody could
change them without a deploy, there were no personal preferences, and there
was no way to manage users (creating an admin meant SQL).

The plan in `docs/plans/organisation-settings-preferences-switcher.md` moves
towards several organisations in one deployment with a switcher. Settings,
preferences and members are its first phases because they work on today's
single organisation and do not depend on partitioning the business tables.

## Decision
1. **Typed settings sections.** Organisation settings are sections (Branding,
   Colours, Locale and formats, Money and tax, Documents incl. number prefixes, Sales Desk), each a
   Pydantic model owning its fields, defaults and validation. Only the values
   an organisation changed are stored (`organisation_settings`, one row per
   organisation and section, as JSON values with decimals as strings). Every
   default reproduces the behaviour before settings existed; the seed
   constants in `settings_defaults.py` are now those defaults.
2. **One change history.** Every settings, profile, logo, icon and member
   change is written to `organisation_settings_history` (before, after, who,
   when, an optional note) and to `audit_events`, and bumps
   `owner_profiles.settings_version`. A save that changes nothing records
   nothing.
3. **Applied everywhere from one resolver.** The screen reads
   `GET /me/context`; PDFs, Excel, emails and "today" read a process cache of
   the resolved settings. `get_current_user` returns the settings version as
   `X-Settings-Version` on every authenticated response and refreshes the
   worker's cache when it moved, so a change reaches every open tab and
   worker on its next request.
4. **Issued documents never change.** The owner snapshot also freezes the
   document look (date style, currency display, header and accent colours);
   NULL on existing snapshots prints the original look.
5. **Personal preferences are per person, screen only.** `user_preferences`
   holds locale, time zone, text size, reduced motion, density, rows per page
   and landing page. The organisation decides whether a personal locale or
   time zone applies. Documents, exports, emails and reports never use
   personal preferences.
6. **Members are per organisation.** `organisation_memberships` holds each
   person's role and status per organisation. Admins invite (a set-password
   link valid 7 days), change roles, deactivate and reactivate. Nobody changes
   themselves; the organisation always keeps an active admin. Role checks read
   the membership of the organisation the request acts in (ADR-0015);
   `users.role` only identifies the platform operator.

## What it does today
- API: `api/app/modules/settings/` (sections, cache, service, router with
  `/settings`, `/settings/history`, `/settings/branding/icon`, `/me/context`,
  `/me/preferences`), `api/app/modules/members/` (`/organisation/members`),
  `api/app/common/document_format.py` (dates, currency labels, colours for
  PDFs and Excel), `api/app/common/reporting_time.py` (time zone from
  settings), `api/app/lib/email.py` (organisation name, sender name, button
  colour), migration `4f8c2d1a9b6e`.
- API, currencies (December 2026): an admin-only Currencies section lists the
  currencies an organisation uses, each with its rate in shillings. The dollar
  rate stays in Money and tax, where managers keep it. `common/currencies.py`
  checks that anything new is in a currency that is on; one that is off keeps
  its records working and reported, and one in use cannot be removed.
- API, organisations (December 2026): `GET /owner/organisations` lists the
  organisations the caller is an admin of, with the details and document
  colours the Settings list shows, and `/{id}/logo` serves each one's logo.
  Both read across organisations, so they check the caller's admin membership
  of each organisation itself, not the role in the current one. An
  organisation the caller does not run is a 404.
- API, phase 1b: `common/fx.py` converts with the Money and tax rates; new
  customers' billing profiles start from its USD and KES defaults; the quote
  builder and `/owner/settings/sales-pricing` read the Sales Desk annual
  discount (the product catalogue is not a setting; it becomes the products
  module); invoice and expense duplicates and deal quotes take
  the Documents due and validity days. `/me/context` carries the Documents
  days for the create forms.
- Web: `OrganisationProvider` (context, theme tokens, formats, favicon, title,
  refetch on version change), `lib/formats.ts` behind `formatCurrency` and
  `formatDate`, Settings tabs Branding, Colours, Locale & formats, Money &
  tax, Documents, Sales Desk, Members and History, and the My preferences
  page. The invoice, quote and expense forms start from the Documents days.

## Business logic & rules
- Colours carrying white text (primary, secondary, document colours) must
  reach WCAG AA (4.5:1) against white; accent is a mark colour and is not
  checked.
- Branding, Colours and Locale are edited by admins and readable by managers;
  Money and tax, Documents and Sales Desk are edited by admins and managers;
  Members and History are admin-only; preferences belong to the person.
- Exchange rates convert for display and price the catalogue in shillings
  only; no stored amount is converted. Tax rates are statutory (petroleum
  rates carry legal date windows) and stay out of settings.
- Billing defaults, the annual discount and due days apply to what is created
  afterwards; existing profiles, quotes and documents keep their values.
- Stage probabilities, rep targets and the onboarding template live in the
  Sales Desk section (migration `7d8e9f0a1b2c`; `/owner` remains as a
  compatibility layer); the template version rule is kept.
- An invitation to an email that already has an account adds a membership
  without revealing anything to the inviter beyond "already a member" for
  this organisation.
- Deactivation revokes the person's refresh tokens and fails their next
  request (`get_current_user` checks `is_active`).

## Consequences
- Positive: formats, branding and time zone change without a deploy;
  documents and screens follow one source; user management exists.
- Negative: one extra indexed read per authenticated request (the settings
  version); a process-wide cache that tests must reset; `users.role` and the
  membership role are duplicated until the tenancy phase.

## Improvements
1. Retire `/owner` as a compatibility layer once the web uses only the
   settings API.
2. Screens for the settings extras that have an API and typed client but no
   page yet.
3. A dark theme once designed; the preference is reserved but not offered.

## Resilience & <1s response rules
- The settings version read is a primary-key lookup; resolved settings are
  cached per organisation and version, so formatting a document or computing
  "today" never queries per row.
- Stored values that stop validating fall back to their defaults field by
  field, so a bad value cannot break screens or documents.
- Email branding falls back to `APP_NAME` if settings cannot be read, so an
  email is never lost to a settings problem.
