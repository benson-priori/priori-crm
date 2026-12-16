import type { RouteObject } from "react-router-dom";

import { SECTIONS } from "@/lib/sections";
import { page } from "@/routes/lazy";
import { section } from "@/routes/section";
import { settingsRoutes } from "@/routes/settings";

/** Accounting. Each step of the plan gives its sections their pages here. */
export const businessCentralRoutes: RouteObject = {
  lazy: page(() => import("@/components/layout/BusinessCentralShell")),
  children: [
    section(SECTIONS.dashboard),
    section(SECTIONS.customers),
    section(SECTIONS.quotes),
    section(SECTIONS.invoices),
    section(SECTIONS.vendors),
    section(SECTIONS.expenses),
    section(SECTIONS.purchaseOrders),
    section(SECTIONS.incomeStatement),
    section(SECTIONS.cashflow),
    section(SECTIONS.salesReport),
    section(SECTIONS.purchasesReport),
    section(SECTIONS.taxReport),
    settingsRoutes,
    section(SECTIONS.preferences, [
      {
        index: true,
        lazy: page(() => import("@/pages/preferences/PreferencesPage")),
      },
    ]),
  ],
};
