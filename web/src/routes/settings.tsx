import type { ComponentType } from "react";
import type { RouteObject } from "react-router-dom";

import { RequireAccess } from "@/components/guards/RequireAccess";
import { SECTIONS } from "@/lib/sections";
import { SETTINGS_PAGES, type SettingsPageKey } from "@/lib/settings/pages";
import { SettingsIndex } from "@/pages/settings/SettingsIndex";
import { page } from "@/routes/lazy";
import { section } from "@/routes/section";

const PAGES: Record<
  SettingsPageKey,
  () => Promise<{ default: ComponentType }>
> = {
  organisations: () => import("@/pages/settings/OrganisationsPage"),
  company: () => import("@/pages/settings/CompanyPage"),
  email: () => import("@/pages/settings/EmailPage"),
  modules: () => import("@/pages/settings/ModulesPage"),
  salesDesk: () => import("@/pages/settings/SalesDeskPage"),
  currencies: () => import("@/pages/settings/CurrenciesPage"),
  money: () => import("@/pages/settings/MoneyPage"),
  payments: () => import("@/pages/settings/PaymentsPage"),
  reports: () => import("@/pages/settings/ReportsPage"),
  branding: () => import("@/pages/settings/BrandingPage"),
  documents: () => import("@/pages/settings/DocumentsPage"),
  formats: () => import("@/pages/settings/FormatsPage"),
  members: () => import("@/pages/settings/MembersPage"),
  security: () => import("@/pages/settings/SecurityPage"),
  history: () => import("@/pages/settings/HistoryPage"),
};

/** Each page has a guard of its own: some are for admins only. */
const pages = (Object.keys(PAGES) as SettingsPageKey[]).map(
  (key): RouteObject => ({
    path: SETTINGS_PAGES[key].path,
    element: <RequireAccess section={SETTINGS_PAGES[key]} />,
    children: [{ index: true, lazy: page(PAGES[key]) }],
  })
);

export const settingsRoutes = section(SECTIONS.settings, [
  {
    lazy: page(() => import("@/components/settings/SettingsLayout")),
    children: [{ index: true, element: <SettingsIndex /> }, ...pages],
  },
]);
