# Business Central web app

The new frontend (see [the plan](../docs/plans/web-redesign.md)). `frontend/` stays live until this one replaces it.

## Run it

Needs Node 22.18 or newer, and the API on port 8000.

```sh
npm ci
npm run dev        # http://localhost:5174
```

The dev server passes `/api` on to `http://localhost:8000`; set `API_PROXY_TARGET` for another address. The app and the API must share one origin everywhere, because the sign-in is a `SameSite=Strict` cookie ([ADR-0023](../docs/adr/0023-session-cookie.md)).

| Command | What it does |
|---|---|
| `npm run typecheck` | Generates the API types, then checks all TypeScript |
| `npm run lint` | ESLint, including the security rules below |
| `npm test` | Unit tests of `src/lib`, with Node's own test runner |
| `npm run build` | Type-checks and builds to `dist/` |
| `npm run preview` | Serves the build with the headers of `vercel.json` |

`/dev/components` shows every shared component. It is there in development only. To see it under the production security policy: `npx vite build --mode gallery --outDir <folder>`, then `npx vite preview --outDir <folder>`.

## API types

`src/lib/api-schema.d.ts` is generated and not committed. It comes from `frontend/openapi.json`, the one committed schema. After an API change, run `python -m scripts.export_openapi ../frontend/openapi.json` in `api/`. CI always exports a fresh one. Use a type with `Schema<"CustomerResponse">`; never copy one by hand.

## Where things are

| Folder | Contents |
|---|---|
| `src/lib` | Plain TypeScript, no React components. Files that are tested import each other relatively, with `.ts`. |
| `src/services` | One file per area of the API |
| `src/hooks` | `useResource`, `useList`, `useSelection`, `useAction`, `useEditForm`, `useUnsavedChanges`, `useKept` and more |
| `src/providers` | Session, organisation, owner profile, confirmations and toasts |
| `src/components/ui` | The shared components |
| `src/components/documents` | Quotes, invoices, purchase orders and expenses: editor, view, list, email, attachments |
| `src/components/payments` | Money received and money paid: the dialog, lists and totals |
| `src/components/statements` | An account with a customer or vendor: screen, summary, print |
| `src/components/reports` | What the reports, income statement and cashflow share: toolbar, files, chart, tables |
| `src/components/dashboard` | The parts of the dashboard |
| `src/components/sales-desk` | The parts of the Sales Desk. Its pages are in `src/pages/desk`, its rules in `src/lib/sales-desk` |
| `src/components/layout`, `guards` | The two shells and who may open what |
| `src/pages` | One default export per page, loaded when opened |
| `src/routes` | The routes, per area |

`src/lib/sections.ts` lists every area with its address, label, icon, modules and lowest role. The menus, breadcrumbs and route guards are all built from it. The platform operator's pages under `/operator` are outside it, because an operator is in no organisation: their addresses and rules are in `src/lib/platform.ts`, and `RequireAuth` keeps everyone else out of them.

## Add a screen

1. Put the API calls in `src/services/<area>.ts`.
2. Write the page with `useList` + `ListTable`, or `useResource` + `ResourceView`.
3. Give the section its pages in `src/routes/business-central.ts` or `sales-desk.ts`. That replaces the "not ready yet" page.

```ts
section(SECTIONS.customers, [
  { index: true, lazy: page(() => import("@/pages/customers/ListPage")) },
  { path: ":id", lazy: page(() => import("@/pages/customers/DetailPage")) },
]),
```

**Lists** keep their search, filters and page in the address. Use `ListToolbar` with `CurrencyFilter`, `FilterSelect`, `PeriodFilter` and `DateFilter`. For bulk actions, pass a `useSelection` to the table and show a `BulkBar`.

**Buttons that call the API** go through `useAction`: it blocks a second click, and shows the API's message if it refuses.

**Documents** share `DocumentEditor`, `DocumentView`, `DocumentList` and `EmailDialog`. They know nothing about customers: the page passes in who the document is for. The API works out every total, through `useDocumentTotals` while someone types (`useTotals` for a form that is not a document). `EmailDialog` takes `at`, the path of what is emailed and its query.

**Purchases** use the same pieces as sales. Choose a vendor with `useVendorField`, which can also add one. `PaymentDialog`, `PaymentList` and `PaymentsCard` take a side: `RECEIVED` or `PAID`. The last two also offer voiding, through `usePaymentVoiding`. `AttachmentsCard` shows and adds files; `src/lib/attachments.ts` checks their type and size first.

**A change that depends on what someone saw**, such as an approval, is sent with the version that was shown. A list row has no version, so load the record first. See `usePurchaseOrderActions`.

**Statements** share `StatementPanel`, `StatementSummary` and `useStatementActions`. Each takes a `StatementSource`: whose account it is, its words, its currencies and how to load it. See `components/customers/customer-statement.ts`. The period and currency are in the address (`src/lib/statements/choice.ts`), and the PDF, Excel file and email are asked for with the same ones.

**Reports** start with `useReport(path)`. It reads the period, comparison and currency from the address and loads the report. Show it in `ReportFrame`, with `ReportFiles` for the PDF, Excel file and print. Ask for anything that belongs to the report with `exact`, so it covers the same days. `Change` shows the difference with the period before, and `good` says whether up is good.

**Figures link to their records.** Build the address with `usePageLink()`: it gives nothing when the person may not open that page. Pass the report's `days` and the statuses it counts, `COUNTED` or `UNPAID` from `src/lib/statuses.ts`. Never write those statuses out again. A list that was opened with filters it has no control for shows them as chips that can be removed.

**The Sales Desk** uses the same lists, forms and dialogs. What can be done with a record is in one hook, such as `useDealActions` or `useSalesQuoteActions`, so its menu is the same in a list, a panel and on its page. A quote being written asks the API for its prices through `useWorkedOut`; nothing is worked out in the browser. A page that is narrowed but is not a list, such as its dashboard, keeps that in the address with `useFilters`.

**Figures for managers** are refused to members by the API. Do not ask for them: check `can()` first, or use an answer that leaves them out, as the dashboard's does.

## Add a form

- **Creating something, in a dialog:** react-hook-form with a zod schema and `submitWith(form, save)`. It puts the API's field errors beside their fields.
- **Editing something on its page:** `useEditForm` + `EditFormPanel`. It warns before changes are lost, follows newer data while nothing is changed, and saves only what differs.
- **A settings section:** `useSettingsForm(key, { schema, toForm, toValue })` + `SettingsForm`. It also makes the form read-only for people who may not change it, and sends the note for the history. Add the page to `src/lib/settings/pages.ts` and `src/routes/settings.tsx`.

`<FormField form={form} name="email" label="Email">{(control) => <Input {...control} />}</FormField>` joins a field to its label, hint and error. Keep one such form on a page: the router can hold back only one at a time.

Amounts and rates are typed as text and sent as text: use `decimal()` and `whole()` from `src/lib/numbers.ts` in the schema, never `Number`.

Images: `<ImagePicker>`. It looks at the file's first bytes, and refuses SVG because it can carry scripts.

## Rules

- **No new packages** without asking first.
- **Security.** No tokens or data in `localStorage` or `sessionStorage`, no HTML strings, no `fetch` outside `src/lib/http.ts`, nothing logged: ESLint refuses these. Redirect targets go through `safePath`. The content security policy in `vercel.json` allows this origin only, so no inline `<script>` or `<style>`. Production (nginx) and staging (LiteSpeed) send the same headers from `deploy/`; `tests/deploy.test.ts` compares them.
- **Hiding is not protection.** `can()` and the guards decide what is offered. The API decides what is allowed.
- **Currencies.** Show an amount with `<Money>` and its own currency. Never add amounts in different currencies.
- **Classes are not merged.** `className` on a shared component is for placing it. A different look is a new variant.
