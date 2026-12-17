# Web redesign plan (Business Central handoff, 2 Dec 2026)

Spec: `D:\src\prioritech\business-central-handoff\DEVELOPER_HANDOFF.md` with the prototype in `prototype/`.
Approach: **keep the FastAPI backend, rebuild the React frontend** to the approved design. Change the backend only where the design can't work without it, and do that as separate, reviewed changes.

## Decisions (14 Dec 2026)

- **Location:** a new `web/` Vite app beside `frontend/`. The plumbing listed in §1 is copied over and cleaned up. `frontend/` stays live until cutover.
- **Dependencies:** drop recharts, react-pdf, vite-plugin-svgr, the radix packages, cva and tailwind-merge. Keep react-hook-form, @hookform/resolvers and zod.
- **Runtime dependencies for `web/`:** react, react-dom, react-router-dom, tailwindcss with @tailwindcss/vite, lucide-react, react-hook-form, @hookform/resolvers and zod. Ask before adding anything else.
- **Sequencing:** align the backend to the spec first (§5), then build screens on it. Done: see §5.

## Decisions (16 Dec 2026, foundation)

- **Sign-in:** the refresh token is in an httpOnly cookie and the access token only in memory ([ADR-0023](../adr/0023-session-cookie.md)). So "Keep me signed in" works without web storage. **The app and the API must share one origin**, also on staging and in development.
- **Fonts:** Poppins (500, 600, 700) and Inter (variable) as woff2 files in `web/src/assets/fonts`, with their licences.
- **Tests:** Node's own test runner, so no test package. Screens are checked by hand until a browser test tool is approved.
- **Development packages:** the ones `frontend/` uses, at the same versions. `openapi-typescript` was run through `npx` there and is a pinned dev dependency here.
- **Menus:** one list, `web/src/lib/sections.ts`, drives the menus, breadcrumbs and route guards. A screen that is not built shows one shared "not ready yet" page, never made-up data.
- **Organisation colours** are for documents. They do not recolour the app.
- **Differences from the prototype:** the faintest grey is only for decoration because it is too hard to read as text, every control has a visible focus outline, and the "New" menu waits until its screens exist.
- **How to build a screen:** [`web/README.md`](../../web/README.md).

## Decisions (16 Dec 2026, Organisations and Settings)

- **Layout:** Settings has a side list of pages in four groups, each with its own address. On phones it is one picker. The prototype has two cards on one page, which could not hold everything the API can set.
- **Two document colours:** the primary and accent colour are for documents only. The app's own saved colours stay as they are.
- **Organisations list:** shows full details of every organisation the person is an admin of, through `GET /owner/organisations`. Where they are not an admin it shows only the name and their role.
- **Removing an organisation** hides it from everyone and keeps its records. Only the platform operator can bring it back. The name must be typed to confirm.
- **Branding:** the prototype's light accents were darkened until white text is readable on them, as the API requires. SVG logos are refused.
- **Document preview:** an example without figures, and the newest real draft invoice as a PDF. The API has no example document.

## Decisions (16 Dec 2026, customers, quotes, invoices and payments)

- **Payments page:** every payment received, in one searchable list. The prototype only shows payments on an invoice.
- **Voiding:** a manager or admin can void a wrong payment and must say why. It stays in the history and counts in no total, past periods included. Payments are never edited or deleted.
- **Draft quotes** can be deleted after their date too.
- **VAT is set on each line.** New lines follow the customer's tax treatment, or start at 16% in KES and zero-rated in other currencies. Documents made with VAT on the whole document keep it until someone unticks it.
- **Currencies:** lists show every currency with a filter. Totals are per currency and never added.
- **Customer credit** is its own line. A customer's balance in a list is the API's figure, which takes off credit in the same currency.
- **Exchange rate:** set on the invoice's page by managers and admins. Until then the rate in Settings is used and marked as an estimate.
- **Due dates** follow the customer's terms, and quotes the validity days in Settings, until someone types a date.
- **Bulk actions** apply only to the ticked rows that allow them, and the button says how many.

## Decisions (17 Dec 2026, customer statements)

- **Where:** a tab on the customer's page with its own address, a summary on the Overview, and links in the customer menu and on an invoice.
- **Period and currency** are in the address. It starts with the last 12 months and every currency, each as its own account. Changing a date switches to custom dates.
- **Files match the screen:** the PDF, Excel file and email use the dates and currency shown. A statement in one currency has that currency at the end of its number.
- **A statement that does not add up** shows a warning, also in the email dialog. It can still be sent.
- **Invoices module:** statements come with it. When it is off there is no tab, link or page.
- **Payments** are plain text on a statement, because they have no page. The invoice they paid is the link.
- **Left out:** the statement in the prototype's "New" menu, until that menu exists.

## Decisions (17 Dec 2026, vendors, purchase orders and expenses)

- **Purchase orders** are never owed. Receiving takes part of a delivery, and billing makes an expense of what arrived, or of the whole order when nothing has arrived yet.
- **Approving:** managers and admins, their own orders included. An order that is approved, received or billed is loaded again first, so nobody approves a version they did not see.
- **An order waiting for approval can still be changed.** It keeps waiting, and the editor says so.
- **An order received without being sent from here** does not show "Sent" among its steps.
- **Expenses are written in a dialog** as one amount and its tax. One from an order, or with several lines, a discount or VAT on the whole, keeps its lines: only its details can be changed.
- **Part-paid expenses can still be changed**, as decided for the API. The total cannot go below what is paid. Cancelling needs no payments.
- **Who sees what:** everyone sees what is owed and overdue. What was spent and paid in all is for managers and admins, who also record payments, approve and cancel.
- **Paying too much** is allowed and becomes credit with the vendor.
- **Vendor payments are voided like customer payments:** by a manager or admin, with a reason. They stay in the history, also when their expense is cancelled afterwards, and count nowhere.
- **No page for all vendor payments.** They are on the vendor and on the expense.
- **Vendor statements** come with the vendors module and show one currency at a time. The screen, PDF, Excel file and email use the same one.
- **Attachments:** 10 MB on an order and 1.5 MB on an expense. They are only downloaded, never opened in the app.

## Decisions (17 Dec 2026, reports and the dashboard)

- **Period, comparison and currency** are in the address of every report. It starts with this financial year, the period before it and the reporting currency.
- **One currency at a time.** Only the tax report converts, to KES. It uses a document's own rate, or else the one in Settings, and marks that as an estimate.
- **Every figure opens what it adds up.** A list opened from a report has the same period, currency and statuses, so its total is the same figure.
- **Ageing** is a tab of the sales and purchases reports, with its own PDF and Excel file. It is always as of today. The prototype has no screen for it.
- **Charts** are in the reports and the cashflow, made without a package, and each can be read as a table. The dashboard has none.
- **What is owed** on the dashboard is as of today, whatever the period. The change next to it compares with the end of the period before.
- **The dashboard has no custom dates.** They are for the reports.
- **Members** see receivables, payables, what needs attention, collection and bills paid. The rest is for managers and admins.
- **Modules that are off** take their figures, chips and links with them.

## Decisions (17 Dec 2026, the Sales Desk)

- **Addresses:** a deal is at `/desk/pipeline/:id`. `/desk/deals/:id` and the old `/sales-desk/...` links, which emails still use, are sent on to the new pages.
- **Pipeline:** a table with a side panel and a full page. The kanban board is left out.
- **One currency at a time** on the dashboard and for the pipeline's figures. It says how many open deals are in other currencies. Where several are shown, each has its own line.
- **Quotes** are priced by the API while they are written. Changing the discount for paying yearly does not change saved quotes ([ADR-0019](../adr/0019-sales-desk-quotes.md)).
- **A draft can keep a product that is no longer sold**, but it cannot be added to another quote.
- **Products:** "Quotes with it" opens the list of them, in place of the prototype's count.
- **Linking a company to a customer:** anyone makes the first link. Changing or removing it is for managers and admins.
- **Modules that are off:** quotes need deals, and writing one needs products. Future pipeline and onboarding each have their own switch.
- **Charts:** only won and lost by month, with the reports' own chart.
- **Payments:** an invoice with nothing left to pay is no longer offered. Paying more than is owed stays allowed.

## 1. What we keep from `frontend/`

The plumbing is sound and already secure by design:

- `lib/api.ts`: single-flight token refresh, org header, a 409/403 org guard, GET retries, 422 → field errors
- `lib/auth-storage.ts`, `session-channel.ts`, `session-cache.ts`, `apiTypes.ts`, and the formats/date/tax helpers
- `services/*`: one API module per domain, typed from OpenAPI
- the Auth, Organisation and OwnerProfile providers, the route guards, and the `use-*-form` hooks
- Vite, Vercel and CI config

## 2. What we rebuild

- `components/ui`: a small set of accessible primitives. Today 33 of the 35 are hand-rolled, and Dialog, Dropdown and Select have accessibility gaps.
- the layouts: the Business Central shell and a separate Sales Desk shell
- every page, and one shared document editor in place of the three near-duplicates
- one `useResource` / `useList` data hook in place of the copy-pasted `useEffect` fetching on every list page (DRY)
- the router, split per area: it is currently one 817-line file

The design tokens from handoff §9 go into `index.css` `@theme`. The rules from §1 apply: purple accent, `⋯` action menus, days left in blue and overdue in red, one currency per view, and no charts on the dashboard.

## 3. Dependency changes (approved)

| Package | Used in | Proposal |
|---|---|---|
| recharts | 2 files | **Drop.** The dashboard has no charts, and Sales Desk bookings can be CSS bars. |
| react-pdf | 1 file | **Drop.** PDFs are rendered on the server; preview them in an `<iframe>` from a blob URL. This also removes the pdf.js worker loaded at runtime from unpkg. |
| vite-plugin-svgr | 9 icons | **Drop.** Use lucide-react. |
| @radix-ui/react-slot, react-label, cva, tailwind-merge | Button and Label | **Drop.** Replace with a few-line `cn()` and variant maps. |
| clsx | used but undeclared | **Drop.** The in-house `cn()` covers it. |
| react-hook-form + @hookform/resolvers | 18 files | **Keep.** |
| zod | 5 files | **Keep.** It validates input at the boundary. |
| Fonts (Poppins, Inter) | — | Self-host the woff2 files, with no CDN. |

## 4. Security fixes in scope

- **Remember me:** done in `web/`. The refresh token is in an httpOnly SameSite=Strict cookie and the access token in memory. `frontend/` still keeps both in localStorage until cutover.
- **CORS:** done. The pattern that let any Vercel project with the right prefix call the API is gone. Production and staging serve the app and the API on one address and need no CORS.
- **Document preview:** PDFs show in an iframe from a blob URL whose type is fixed to PDF. The iframe is not sandboxed, because Chrome's PDF viewer does not run in a sandbox. No third-party script is loaded at runtime.
- **Security headers at cutover:** in the repository. `deploy/nginx-site.conf` and `deploy/staging.htaccess` have the headers of `web/vercel.json`, a test compares them, and CI serves the build with the nginx site. On the droplet they are added by hand after the first deploy ([deployment.md §5.5](../operations/deployment.md)).
- **OpenAPI:** done. `frontend/openapi.json` is current and is the one committed schema for both apps.

## 5. Backend gaps the design depended on

Settled and built before the frontend. The decisions are in [the ADRs](../adr/README.md); this table is how things stood on 14 Dec 2026.

Handoff rule 7, "preserve existing calculations", conflicts with the spec in these places. Each needs a decision before its screen is built.

| Area | Today | Spec |
|---|---|---|
| Invoice status | paid, partial and overdue are stored, and a cron job sets overdue | derived as of a date |
| Overpayment | allowed | amount ≤ balance |
| Cancel invoice | allowed with payments | only when there are no payments |
| Discount rounding | largest remainder, ROUND_DOWN | `round(line×disc/sub)`, which can differ by 1 cent |
| Customers | one billing profile per currency | one currency per customer, which locks |
| Purchase orders | draft → sent → paid, and POs take payments | approve → receive → bill to expense; a PO is never a payable |
| Expenses | no category, discount or PO link | all three |
| Statements | no outstanding list, ageing or reconciliation check | all three |
| Income statement | no cost of sales, and `/overview` includes VAT | COGS, gross profit, excluding VAT |
| Cashflow | document totals by document date | payments, plus starting cash |
| Dashboard | balance, income and charts | 6 figures, needs-attention chips, 2 performance sections |
| Branding | no bank or M-Pesa fields | payment details on invoices |
| Organisations | created by the operator only | Add and Remove in Settings |
| Sales Desk | a company is a BC customer; deal quotes are BC quotes; products are USD per seat | separate companies, SD quotes with sync, seat/service products in KES and USD |

## 6. Build order (from handoff §11, adjusted)

1. **Built:** foundation: tokens, fonts, `cn`, primitives, shells, router split, data hooks, auth screens.
2. **Built:** Organisations and Settings, with My preferences.
3. **Built:** Customers, quotes, invoices and payments.
4. **Built:** Customer statements.
5. **Built:** Vendors, purchase orders, expenses, vendor payments and the vendor statement, on the new purchase order model.
6. **Built:** Reports, with the income statement and cashflow, then the Dashboard.
7. **Built:** Sales Desk: products, companies, pipeline, quotes, onboarding, future pipeline and its dashboard.

8. **Built:** The platform operator's pages: organisations, their modules and the history.

Every screen is built. The deploy workflows ship `web/` from the day they are merged. What is left is the cutover itself.

Each step goes on its own branch off `develop`, as a PR with lint, typecheck and build passing, with screenshots at 1280px and 375px.
