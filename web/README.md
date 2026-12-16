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
| `src/hooks` | `useResource`, `useList`, `useUnsavedChanges`, `useObjectUrl` |
| `src/providers` | Session, organisation, owner profile, confirmations and toasts |
| `src/components/ui` | The shared components |
| `src/components/layout`, `guards` | The two shells and who may open what |
| `src/pages` | One default export per page, loaded when opened |
| `src/routes` | The routes, per area |

`src/lib/sections.ts` lists every area with its address, label, icon, modules and lowest role. The menus, breadcrumbs and route guards are all built from it.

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

## Rules

- **No new packages** without asking first.
- **Security.** No tokens or data in `localStorage` or `sessionStorage`, no HTML strings, no `fetch` outside `src/lib/http.ts`, nothing logged: ESLint refuses these. Redirect targets go through `safePath`. The content security policy in `vercel.json` allows this origin only, so no inline `<script>` or `<style>`.
- **Hiding is not protection.** `can()` and the guards decide what is offered. The API decides what is allowed.
- **Currencies.** Show an amount with `<Money>` and its own currency. Never add amounts in different currencies.
- **Classes are not merged.** `className` on a shared component is for placing it. A different look is a new variant.
