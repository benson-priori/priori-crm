# Organisation settings, preferences and switcher

- **Status:** In progress: phases 1 to 6 are built on the API; the platform console screen and some settings screens remain (see Progress)
- **Date:** 2026-09-27
- **Shared doc:** [Priori CRM: organisation settings, preferences and switcher](https://claude.ai/code/artifact/56ff6f6e-3157-4696-a204-715a20098ab2) (the version people comment on; this file is the copy implementation works from)
- **Related:** ADR-0004, ADR-0006, ADR-0009, ADR-0011, ADR-0015 (tenancy), ADR-0016 (settings), ADR-0017 (products)

priori-crm can have full organisation settings, personal preferences and an organisation switcher in six phases after a decision phase. Settings and preferences come first and work on today's single organisation. The switcher ships last, once every record carries its organisation, because switching earlier would show one organisation's customers and invoices under another's name.

Work through the phases in order. Each phase is its own branch and pull request off `develop`, and each leaves today's single organisation fully working.

## Progress

| Date | Change |
| --- | --- |
| 2026-09-28 | Branch `feat/organisation-settings`: phase 1 (Branding, Colours, Locale and formats, History, applied on screen, PDFs, Excel, emails and "today"), phase 2 (My preferences) and, pulled forward from phase 3, per-organisation members (invite, roles, deactivate). ADR-0016. |
| 2026-09-28 | Same branch, phase 1b: Money and tax (exchange rates with a "checked on" date, new-customer billing defaults), Documents (invoice, quote and expense days) and Sales Desk (price list, annual discount, plus the profile's stage probabilities, rep targets and onboarding template on one screen). |
| 2026-10-01 | The product catalogue is taken out of settings: products become their own module on `feature/products`, stacked on this branch. The annual discount stays in the Sales Desk section; until products land, the quote builder prices the seed catalogue. |
| 2026-10-01 | Tenancy built (ADR-0015): every business table carries `owner_profile_id`, PostgreSQL row-level security, memberships with a role per organisation, sign-in choice step and `/auth/switch-organisation`, organisations created by the platform operator, per-organisation numbering and prefixes, `scripts/import_organisation.py` for the Veripay case. Exports now stamp `multi_tenant` and the organisation id. The code is the reference where this plan differs. |
| 2026-10-01 | Branch `feature/products`: products are their own tenant-scoped module (`/api/v1/products`, ADR-0017). Existing organisations are seeded from their stored catalogue or the design SKUs; quote and invoice lines gain `product_id`; the quote builder, price list and nurture read the products table. The annual discount stays in Sales Desk. |

Changes to the plan since it was written:

- **Colours are their own section**, separate from Branding, with document colours alongside the app colours.
- **Members come early.** Memberships with a role each, and member management, ship with the settings. Until the tenancy phase, `users.role` stays the enforced role and is kept equal to the membership role.
- **Phase 6 folds Veripay in.** Veripay already runs as a second deployment with its own database, so going multi-organisation means migrating its data into the shared database (ids, document numbers, files), not only creating a new organisation.
- **Organisations are addressed by slug.** The target is one deployment with the organisation resolved by a slug, never the raw id; the switcher and `?org=<slug>` links follow that.
- **Tax rates stay out of settings.** They are statutory: the petroleum rates have legal date windows that the API enforces, so an organisation cannot edit them. Money and tax holds exchange rates and billing defaults only.
- **Document number prefixes are done.** Numbering runs through `reference_sequences` and database triggers, per organisation; the Documents section holds the invoice, quote, expense and purchase order prefixes, and numbers continue across a prefix change.
- **Currencies are USD and KES only.** They are fixed by the billing-profile model (one USD and one KES profile per customer). EUR and GBP were removed (migration `5a1b2c3d4e5f`; the API rejects them).
- **Sales Desk profile columns moved into the section.** Stage probabilities, rep targets and the onboarding template now live in the Sales Desk settings section (migration `7d8e9f0a1b2c`). `/owner` stays as a compatibility layer.
- **Products are not a settings section.** The product catalogue becomes its own module (ADR-0017). The annual discount is a Sales Desk setting.

## What XCODE does, and what to copy or fix

XCODE's settings design is sound and worth copying: typed sections, a change history, one read that every member can use, and effective values that respect organisation locks. Its gaps are things it stores but never applies, and it allows only one organisation per person.

| Area | XCODE today | For priori-crm |
| --- | --- | --- |
| Sections | Organisation details, Brand, Locale and time, Security policy; each validated and saved on its own | Copy, as a section registry with one Pydantic model per section |
| Change history | Every save records section, who, when, before, after and a reason; a save that changes nothing records nothing | Copy, and show it under Settings > History |
| One read for every member | `GET /setup/appearance`: name, brand, logo, effective formats, own preferences | Copy, widened to a session context that also lists the person's organisations |
| Effective values | Organisation value, or the person's own where the organisation allows overriding it | Copy the resolver and the per-preference locks |
| Applying the brand | Colours written into CSS tokens, with hover and tint shades mixed from them; logo in the top bar; tab title | Copy on Tailwind v4 theme variables; add favicon, PDFs and emails |
| Colour check | Brand colours must reach WCAG AA (4.5:1) against the page surfaces | Copy |
| Logo | PNG, JPEG or WebP up to 256 KB, type checked from the bytes, SVG refused | Copy the rules on top of priori-crm's existing StorageService |
| Theme | Light, dark or system is saved but never applied | Fix: offer a theme only once dark tokens exist |
| Text direction | Worked out from the locale but never set on the page | Fix: set `lang` and `dir` on `<html>` |
| Extra brand fields | Dark logo, favicon, terms and privacy links exist in the model but cannot be edited | Fix: make them editable, or leave them out |
| Other people's screens | A saved change reaches others only when they reload | Fix: a settings version on every API response; the app refetches when it moves |
| Organisations per person | Exactly one; no switcher | Fix: memberships with a role each, and a switcher |
| Error messages | "Invalid format settings" without naming the field | Fix: field-level errors from Pydantic, shown under the field |
| Text size | CSS `zoom` on the page | Fix: root font size, since Tailwind sizes in rem |
| Unenforced controls | Password rules and "Allow PIN sign-in" were shown without doing anything, then hidden | Rule: show only settings that change behaviour |

## Where priori-crm starts

priori-crm is a single-organisation app today. The organisation is one `owner_profiles` row with a fixed id, no business table records which organisation it belongs to, and most formats and branding are hard-coded. Checked against `develop` at 4ecd0ff4.

| Area | Today | What it means for this plan |
| --- | --- | --- |
| Organisation | One `owner_profiles` row with the fixed id `SINGLETON_PROFILE_ID`; `get_or_create()` only manages that row | It becomes the organisation (tenant) row; keep the table name, as ADR-0009 keeps internal names |
| Tenant key | None on customers, invoices, quotes, deals, vendors, expenses, purchase orders, prospects, onboardings, audit events or the email outbox | The switcher must wait until every record carries its organisation |
| People | `users.role` is global (admin, manager, member, platform_operator); the access token holds only `sub` | Roles move onto a membership per organisation; the token gains an `org` claim |
| Settings screens | Organisation, Documents, and read-only Modules; Sales Desk settings (stage probabilities, rep targets, onboarding template) sit on the profile with no screen of their own | Rebuild as the full Settings section below |
| Time zone | `REPORTING_TIMEZONE` environment variable (Africa/Nairobi), cached for the whole process | Becomes an organisation setting; "today" is worked out per organisation |
| Formats on screen | `formatCurrency` and `formatDate` hard-code en-KE and "Ksh"; they are used 135 times in 31 files | Keep the functions, feed them the organisation's formats; pages barely change |
| Formats on documents | PDFs print dates as `%b %d, %Y` in fixed purple colours (`_PRIORI_*`); Excel and PDFs map currency symbols from fixed tables | PDFs, Excel and emails read the organisation's settings |
| Branding | Static `/logo.svg` in the sidebar, `APP_NAME` from the environment in emails and PDF fallbacks, fixed Tailwind tokens such as `--color-priori-purple`; no dark theme | Brand comes from settings and is painted into the same tokens |
| Hidden settings | FX rates, product catalogue, billing-profile defaults and annual discount are Python constants; tax rates, currencies and the 30-day due date are frontend constants | Move each into an organisation setting with today's value as its default |
| Preferences | None, and there is no `/me` endpoint | New |
| Tenancy design | ADR-0014 "Tenancy strategy" is Proposed on the unmerged branch `duo/feature/71-tenancy-readiness`, with its Phase A console work. It picks one shared database, an `owner_profile_id` on every row and PostgreSQL row-level security, in phases T1 to T6 | Build on it. Two changes: its T1 allows one organisation per person, which the switcher replaces, and its number now clashes with ADR-0014 (logical dumps) on `develop`. ADR-0012 is reserved for access control (#67) |

## Organisation settings

Settings become ten sections under one Settings area, each saved and validated on its own. Every value that is hard-coded today keeps its current value as the default, so nothing changes until someone edits it.

| Section | What it holds | Edited by | Where it shows |
| --- | --- | --- | --- |
| Organisation profile | Legal name, trading name, registration number, KRA PIN, VAT registered and rate, address, city, country, phone, email, website, location watermark, and a new short name (slug) | Admin, Manager | Document headers (snapshotted when issued), the switcher, emails |
| Branding | Display name; logo, logo for dark backgrounds and app icon; primary, secondary and accent colours (AA-checked); document accent colour; email sender name and footer; support email; terms and privacy links | Admin | Sidebar, header, tab title, favicon, PDFs, emails |
| Locale and formats | Locale (en-KE), time zone (replaces `REPORTING_TIMEZONE`), date style, 12 or 24-hour clock, first day of week, fiscal year start, number grouping and decimals, currency display (Ksh, KES or symbol), reporting currency, and which of these members may override | Admin | Every amount and date on screen, PDFs, Excel, emails, and "today" for overdue items and reports |
| Money and tax | Document currencies (USD and KES today), FX rates per currency with the date they apply from, tax rates and the default tax treatment, billing-profile defaults per currency | Admin, Manager | Quotes, invoices, purchase orders, expenses, report conversions |
| Documents | Number prefix and pattern per document type (INV, QT, PO, EXP; new documents only), default due days (30 today), default payment terms, default terms and send-email message per document type, jurisdiction | Admin, Manager | Create forms, send dialogs, PDFs |
| Sales Desk | Deal stage probabilities, rep quarterly targets, annual billing discount, onboarding task template | Admin, Manager | Sales Desk dashboard, pipeline, quote builder, onboarding checklists |
| Security | Session length within the platform limits, idle sign-out, minimum password length (never below the platform minimum), email domains allowed for invitations | Admin | Sign-in and token lifetimes; only settings the API enforces are shown |
| Members | Invite people, set each person's role in this organisation, deactivate or remove them | Admin | The switcher, every role check |
| Modules | Read-only; granted by the platform operator (ADR-0011) | Platform operator | Navigation and route gates |
| History | Every settings change: section, who, when, before, after and an optional note | Admin (read only) | Settings > History |

## Personal preferences

Each person gets a My preferences page. Preferences belong to the person and follow them into every organisation. Where an organisation locks a preference, the page shows the organisation's value and says it is set for everyone.

| Preference | Values | Organisation can lock it | Applies to |
| --- | --- | --- | --- |
| Name, avatar, phone | Free text, image | No | Header, avatars, mentions |
| Default organisation | Any organisation the person belongs to | No | Where sign-in lands |
| Locale | BCP 47, for example en-KE | Yes | Amounts and dates on screen |
| Time zone | IANA, for example Africa/Nairobi | Yes, locked by default | Times on screen |
| Clock | Organisation default, 12-hour, 24-hour | Yes | Times on screen |
| Theme | Organisation default, light, dark, system | Yes | Whole app; offered only once dark tokens exist |
| Text size | 100% to 150% | No | Whole app |
| Reduced motion | On or off | No | Animations and transitions |
| Density | Comfortable or compact | No | Tables and lists |
| Rows per page | 25, 50 or 100 | No | Every list |
| Landing page | Dashboard, Sales Desk, Invoices and so on | No | After sign-in and after switching |
| Sidebar | Expanded or collapsed, remembered | No | Sidebar |
| Email notifications | Per event, such as a deal assigned or an invoice overdue | No | Email outbox; later phase |

Screens use personal preferences. PDFs, Excel exports, emails and reports always use the organisation's settings, so a document looks the same whoever prints it.

## Applied everywhere

One resolver works out the effective settings, and everything reads from it: the browser through a single context request, and PDFs, exports, emails, reports and scheduled jobs on the server. A save bumps the organisation's settings version, and every open tab picks the change up on its next request.

```mermaid
flowchart TB
  subgraph Stored["Stored per organisation"]
    OP["Organisation<br/>owner_profiles: name, logos, version"]
    OS["Settings<br/>organisation_settings: one row per section"]
    UP["Preferences<br/>user_preferences: one row per person"]
    OM["Memberships<br/>person, organisation and their role"]
  end
  R["Settings resolver<br/>built-in defaults, then stored sections, then allowed personal overrides<br/>cached per organisation and settings version"]
  Stored --> R
  subgraph Browser["In the browser, every page"]
    CTX["GET /me/context<br/>you, your organisations, effective settings"]
    PROV["OrganisationProvider<br/>paints brand colours into Tailwind tokens<br/>sets formatters, tab title, favicon, lang, dir<br/>refetches when X-Settings-Version moves<br/>remounts every page on a switch"]
    PAGES["Every page<br/>amounts and dates through formatCurrency and formatDate; logo, colours, menu"]
    CTX --> PROV --> PAGES
  end
  subgraph Server["On the server, organisation formats only"]
    PDF["PDFs<br/>issued header snapshot, organisation dates, currency display and document colour"]
    XLS["Excel exports<br/>organisation currency and date formats"]
    MAIL["Emails<br/>sender name, logo, footer, support email"]
    JOBS["Reports and scheduled jobs<br/>'today' in the organisation's time zone"]
  end
  R -- each tab reads it --> CTX
  R -- each render reads it --> Server
```

Screens may use personal overrides; everything produced on the server uses the organisation's settings only.

**In the browser**

- `OrganisationProvider` replaces `OwnerProfileProvider` as the one bootstrap. It holds the active organisation, its settings and modules, and the person's preferences.
- Brand colours are written onto `:root` as the existing Tailwind v4 variables (`--color-priori-purple` and its family), with hover and tint shades mixed by `color-mix`, as XCODE does. Page markup does not change.
- `formatCurrency` and `formatDate` keep their signatures and read cached `Intl` formatters built from the effective settings. Their callers only lose hard-coded "KES" and "en-KE" arguments.
- The provider also sets the tab title, favicon, `lang`, `dir`, root font size and a reduced-motion flag. The sidebar shows the organisation's logo instead of `/logo.svg`.
- Every API response carries `X-Settings-Version`. When it differs from the loaded one, the provider refetches the context, so other people see a change on their next request instead of after a reload.

**On the server**

- A `get_org_settings` dependency returns the resolved settings for the request's organisation, cached by organisation and settings version.
- `reporting_date()` takes the organisation's time zone instead of the process-wide `REPORTING_TIMEZONE`; its cache is keyed by zone.
- `pdf.py`, `excel.py` and the email templates take a format object built from settings. It replaces the fixed `%b %d, %Y` dates, the `_PRIORI_*` colours, the currency symbol tables and `APP_NAME`.
- Issued documents keep their look: the owner snapshot also records the date style, currency display and document colour, so a reprinted invoice matches the original.

## The organisation switcher

The switcher changes which organisation the token is for; the page never decides that. Sign-in lands in the person's default organisation, or asks when there is none, and every switch re-issues the tokens.

```mermaid
flowchart LR
  SIGNIN["Sign in<br/>password, then emailed code"] --> SEVERAL{"Member of several?"}
  SEVERAL -- yes --> PICK["Pick organisation<br/>default one is preselected"]
  SEVERAL -- "no, only one" --> TOKEN
  PICK --> TOKEN["Token issued<br/>org claim + the membership's role"]
  TOKEN --> WORK["Working in one organisation<br/>requests carry X-Organisation-Id<br/>a mismatch is refused (409)"]
  WORK -- to switch --> SWITCH["Switch in header<br/>person picks another organisation"]
  SWITCH --> UNSAVED["Unsaved changes?<br/>asks to keep or discard them"]
  UNSAVED --> API["API switches<br/>checks membership, revokes old token, issues a new pair"]
  API --> RELOAD["App reloads<br/>other tabs follow; pages refetch"]
  RELOAD -- new token in place --> WORK
```

The switcher sits in the header beside the person's name and is hidden for people with one organisation.

- **One authority.** The token's `org` claim decides which organisation a request acts in. The tab also sends `X-Organisation-Id`, and the API refuses a mismatch with 409, so a tab that has not caught up cannot write into the wrong organisation.
- **Other tabs.** Tokens are shared through browser storage, so a switch is announced on a `BroadcastChannel`. Other tabs reload into the new organisation and say so.
- **Unsaved work.** Switching from a page with unsaved changes asks first, using the existing `useConfirm`.
- **Clean slate.** The app remounts under the organisation id, so no list, form or cached value from the previous organisation survives.
- **Roles.** Each membership has its own role, and `require_role` reads the role for the token's organisation. `PLATFORM_OPERATOR` stays on the user, outside every organisation (ADR-0011).
- **Who appears.** Only active memberships in active organisations are listed. A suspended organisation (Phase A status) drops out of the switcher.
- **Links.** Links in emails carry `?org=<slug>`. Opening one switches to that organisation when the person belongs to it, and shows "not found" otherwise.
- **Audit.** Every switch writes `auth.organisation_switched` with both organisation ids.
- **Invitations.** Inviting someone gives the same response whether or not the email already has an account anywhere, as ADR-0014 requires.

## Data model and API

Four new tables carry settings, their history, memberships and preferences; `owner_profiles` stays the organisation row. Settings are stored as one JSON value per section, merged over defaults held in code, so adding a field needs no migration.

| Change | What it holds | Notes |
| --- | --- | --- |
| `owner_profiles`: add `slug`, `status`, `settings_version` | Unique short name; active or suspended; a counter bumped by every settings save | `status` comes from Phase A on the tenancy branch |
| `owner_profiles`: add `logo_dark_storage_key`, `icon_storage_key` | Extra branding images under `tenants/<owner_id>/branding/` | Today's logo rules, plus XCODE's size and file-type checks |
| New `organisation_settings` | `owner_profile_id`, `section`, `value` (JSONB), `updated_by`, `updated_at`; one row per organisation and section | One Pydantic model per section holds its defaults and validation |
| New `organisation_settings_history` | `owner_profile_id`, `section`, `before`, `after`, `note`, `actor_id`, `occurred_at`, `settings_version` | Append-only; each row is also written to `audit_events` |
| New `organisation_memberships` | `user_id`, `owner_profile_id`, `role`, `status`, `invited_by`, `created_at`; unique per person and organisation | Replaces the organisation part of `users.role`; backfilled with one row per user for today's organisation |
| New `user_preferences` | `user_id`, `default_owner_profile_id`, `locale`, `time_zone`, `hour12`, `theme`, `font_scale`, `reduced_motion`, `density`, `page_size`, `landing_page`, `sidebar_collapsed` | Empty means "use the organisation's value" |
| Profile columns that are really settings | PO defaults, jurisdiction, onboarding template and version, stage probabilities, rep targets | Move into the Documents and Sales Desk sections; the template version rule is kept |
| `owner_profile_snapshots`: add `date_style`, `currency_display`, `document_colour` | The look of an issued document | Also gains `owner_profile_id`, per ADR-0014 T3 |
| `owner_profile_id` on every business table, and owner-prefixed `reference_sequences` keys | Which organisation each record and number belongs to | ADR-0014 T2 to T4: add, backfill, then make required |

| Endpoint | Who | What it does |
| --- | --- | --- |
| `GET /api/v1/me/context` | Any member | The person, their memberships, the active organisation, effective settings, modules, preferences and the settings version |
| `GET /api/v1/settings` | Admin, Manager | Every section, stored and resolved |
| `PUT /api/v1/settings/{section}` | Per section, as listed above | Saves one section from `{value, note}`; a 422 names each bad field; a save that changes nothing records nothing |
| `GET /api/v1/settings/history` | Admin | Settings changes, newest first, paged |
| `PUT` and `DELETE /api/v1/settings/branding/{logo, logo-dark, icon}` | Admin | Upload or remove a branding image |
| `GET` and `PUT /api/v1/me/preferences` | The person | Their preferences, which ones the organisation locks, and the organisation's values |
| `POST /api/v1/auth/verify-otp` (changed) | Anyone signing in | Tokens for the default organisation, or a short-lived choice token and the list of organisations |
| `POST /api/v1/auth/select-organisation` | Holder of a choice token | Tokens for the chosen organisation |
| `POST /api/v1/auth/switch-organisation` | Any member | A new token pair for another organisation the person belongs to |
| `POST /api/v1/auth/refresh` (changed) | Any member | Renews within the same organisation, which the refresh token now records |
| `GET`, `POST`, `PATCH /api/v1/organisation/members` | Admin | List, invite, change role, deactivate |
| `POST /api/v1/platform/owners` | Platform operator | Create an organisation and invite its first admin |
| `/api/v1/owner` (existing) | As today | Kept as a thin layer over the new sections until the frontend moves, then removed |

## Delivery phases

Seven phases, each shippable on its own and each leaving today's single organisation working. Phases 1 and 2 deliver settings and preferences people can use straight away; phases 3 to 5 follow ADR-0014's T1 to T6; phase 6 turns the switcher on.

| Phase | Delivers | Where | Gate before the next phase |
| --- | --- | --- | --- |
| 0 · Decide | Renumber and amend the tenancy ADR, write the settings ADR, merge Phase A | Docs, API, Web | Tenancy ADR renumbered and amended for several memberships; settings ADR accepted |
| 1 · Organisation settings | Sections, history, `/me/context`, `OrganisationProvider`; PDFs, Excel and emails read settings | API, Web | No hard-coded en-KE, Ksh, date patterns or `_PRIORI_` colours left, checked in CI |
| 2 · Personal preferences | My preferences page, organisation locks, text size, density, rows per page, landing page | API, Web | Every preference changes the screen; locked ones show the organisation's value |
| 3 · Memberships and switcher plumbing | Role per membership, org claim, select and switch endpoints; switcher built but hidden | API, Web | Every role check reads the membership; no `SINGLETON_PROFILE_ID` reads remain |
| 4 · Records carry their organisation | ADR-0014 T2 to T4: masters, then documents and numbering, then line items and files | API, database | Every business table has a required `owner_profile_id`; isolation tests pass per module |
| 5 · Isolation backstop | ADR-0014 T5 and T6: per-organisation jobs, audit and rate limits; row-level security | API, database, jobs | Isolation tests still pass with the app's own filters switched off |
| 6 · Go multi-organisation | Second organisation onboarded; switcher, member invites and `?org=` email links turned on | API, Web | Second organisation live through the runbook checklist |

ADR-0014 rates T3 (documents and numbering, inside phase 4) as the largest and riskiest step, so it runs after the masters wave on purpose.

### Phase 0 · Decide

- **Docs:** renumber the tenancy ADR from `71-tenancy-readiness` (0014 is taken on `develop`) and amend its T1: memberships are many-to-many from the start, sign-in asks for an organisation when there is no default, and a switch re-issues the tokens. Write a settings and preferences ADR from this plan.
- **API, Web:** rebase Phase A from the same branch (tenant status, suspension, operator audit, isolation contract) onto `develop` and merge it.

### Phase 1 · Organisation settings

- **API:** section registry and Pydantic models for Profile, Branding, Locale and formats, Money and tax, Documents, Sales Desk and Security; the settings and history tables; the `/settings` endpoints; `/me/context`; the `X-Settings-Version` header; a `get_org_settings` dependency; `reporting_date()` per organisation.
- **API:** PDFs, Excel and emails format from settings. FX rates, tax rates, due days and billing defaults are read from settings, with today's values as defaults. The product catalogue is not a setting: it is the products module's. `/owner` stays as a compatibility layer.
- **Web:** `OrganisationProvider` replaces `OwnerProfileProvider`; it sets the Tailwind variables, tab title, favicon, `lang` and `dir`, and backs `formatCurrency` and `formatDate`. The sidebar shows the organisation's logo.
- **Web:** the Settings area is rebuilt with tabs for Organisation, Branding, Locale and formats, Money and tax, Documents, Sales Desk, Security, Modules and History, on react-hook-form and zod, with errors under each field.

### Phase 2 · Personal preferences

- **API:** the `user_preferences` table and `/me/preferences`, returning which preferences the organisation locks; the resolver applies a personal value only where it is allowed.
- **Web:** a My preferences page in the header menu. Locked fields show the organisation's value. Text size sets the root font size; density, rows per page (feeding `PAGINATION_DEFAULTS`) and the landing page take effect across the app. The theme control stays hidden until dark tokens exist.

### Phase 3 · Memberships and switcher plumbing

- **API:** `organisation_memberships` with its backfill; a role per membership; an `org` claim on access and refresh tokens; a `resolve_owner_id` dependency replacing every `SINGLETON_PROFILE_ID` read, `require_module` included; the select and switch endpoints; the `X-Organisation-Id` check; switch auditing; the members endpoints.
- **Web:** a choose-organisation step after the emailed code; the header switcher, hidden while everyone has one membership; `BroadcastChannel` between tabs; the remount on switch; a Members tab in Settings.

### Phase 4 · Records carry their organisation

- **API, database:** add, backfill, then require `owner_profile_id` on the masters, then on documents with per-organisation numbering, then on line items, payments, attachments and file paths. Every service query filters by the resolved organisation, and unique keys become per organisation.
- **Web:** no screen changes; regenerate the OpenAPI types.

### Phase 5 · Isolation backstop

- **API, database, jobs:** audit events and the email outbox gain the organisation; scheduled jobs loop over active organisations, each in its own time zone; rate-limit keys include the organisation. A migrator and runtime database role split, `FORCE ROW LEVEL SECURITY` and `SET LOCAL app.current_org` make a forgotten filter return nothing. Export stamps change from `single_organization` to `multi_tenant`.

### Phase 6 · Go multi-organisation

- **API:** the platform operator creates the second organisation and invites its first admin; invitation emails; `?org=` links in every email.
- **Web:** the switcher becomes visible; admins invite members; the operator console gains a create-organisation form; a dark theme, if one has been designed.

## Rules and safeguards

These hold in every phase and are worth turning into review checklist items and tests.

- **Organisation comes from the token only.** A request with no resolved organisation is refused before any SQL runs; the header check only catches stale tabs.
- **Two layers of isolation.** Every query filters by organisation, and row-level security returns nothing when a filter is forgotten (ADR-0014). A query path with neither blocks a release.
- **Operators see no business data.** The platform operator manages organisations and modules, never customers or invoices (ADR-0011).
- **Issued documents never change.** The owner snapshot freezes the header, date style, currency display and document colour when a document is issued.
- **Defaults apply to new work only.** Changing terms, due days, number prefixes or the onboarding template affects documents and checklists created afterwards. Numbers are never reused within an organisation.
- **Documents follow the organisation.** PDFs, exports, emails and reports use the organisation's settings, never the viewer's preferences.
- **Every settings save is recorded.** History keeps section, who, when, before and after; a save that changes nothing records nothing. Preference changes stay out of the organisation's history.
- **Show only what works.** A setting appears in the Settings area only once the API enforces or applies it.
- **Validate at both ends.** Pydantic on the API and zod in the form share the same limits, and every error names its field.
- **Brand assets are checked.** Colours must reach WCAG AA (4.5:1) against the page surfaces. Images are raster only, size-capped and type-checked from their bytes; SVG is refused.
- **Settings reads stay cheap.** Resolved settings are cached by organisation and settings version, keeping ADR-0006's under-1-second budget; `/me/context` is one indexed read per table.

## Decisions needed

Each has a proposed answer; the first three are needed before phase 0 closes.

- [ ] **Roles per organisation.** Keep admin, manager and member, or wait for the access-control work reserved as ADR-0012 (#67)? Proposed: keep the three roles on the membership now, and let #67 build on the membership.
- [ ] **Who creates organisations.** Platform operator only, or can an admin start a new one? Proposed: operator only at first, matching ADR-0011.
- [ ] **One address or one per organisation.** Proposed: one shared address with the switcher; per-organisation subdomains would need their own ADR, as ADR-0014 notes.
- [ ] **Personal time zone.** Should people see times in their own zone? Proposed: allowed but locked by default; documents and reports always use the organisation's.
- [ ] **Dark theme.** It needs a design and a token audit first. Proposed: leave it out until designed, rather than ship a switch that does nothing.
- [ ] **FX rates.** Typed in per organisation, or fetched from a feed? Proposed: typed in with an effective date, as today's constants are fixed.
- [ ] **Notes on settings changes.** Required or optional? Proposed: optional. XCODE's required reasons ended up filled in automatically and said little.
- [ ] **Document currencies.** Stay with USD and KES, or allow others per organisation? Proposed: a per-organisation list, starting with USD and KES.

## Sources

Checked in the local repositories on 27 September 2026.

**XCODE (`develop`, after PRs #1 to #3)**

- `apps/api/Domain/Organization.cs`: sections, validation, contrast check, logo rules, preferences, effective-settings resolver
- `apps/api/Api/OrganizationEndpoints.cs`: settings, logo, appearance and preferences endpoints; change history
- `apps/api/Application/AuthService.cs`: token issuance from a single active membership
- `apps/web/lib/appearance.ts`, `apps/web/lib/format.ts`, `apps/web/components/PreferencesView.tsx`, `apps/web/components/OrganizationSettingsView.tsx`
- `docs/reviews/settings-setup-review.md`: findings S6, S7, S8 and S22 behind the gaps listed above

**priori-crm (`develop` at 4ecd0ff4)**

- `api/app/modules/owner/models.py`, `router.py`: the singleton profile, module entitlements, snapshots
- `api/app/modules/auth/models.py`, `api/app/common/security.py`, `api/app/common/dependencies.py`: users, tokens, role and module gates
- `api/app/constants/settings_defaults.py`, `api/app/common/fx.py`, `api/app/common/reporting_time.py`, `api/app/lib/config.py`
- `api/app/common/pdf.py`, `api/app/common/excel.py`: fixed date patterns, colours and currency symbols
- `frontend/src/hooks/OwnerProfileProvider.tsx`, `frontend/src/hooks/useAuth.tsx`, `frontend/src/lib/utils.ts`, `frontend/src/lib/constants.ts`, `frontend/src/lib/auth-storage.ts`, `frontend/src/index.css`, `frontend/src/components/layout/settings-layout.tsx`
- `docs/adr/0004-authentication-and-security.md`, `docs/adr/0009-rebrand-to-business-central-presentation-only.md`, `docs/adr/0011-platform-operator-and-tenant-scoped-module-entitlements.md`, `docs/adr/README.md`
- Branch `duo/feature/71-tenancy-readiness`: `docs/adr/0014-tenancy-strategy.md` (Proposed) and the Phase A changes
