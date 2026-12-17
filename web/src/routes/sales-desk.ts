import type { RouteObject } from "react-router-dom";

import { SECTIONS } from "@/lib/sections";
import { page } from "@/routes/lazy";
import { guarded, section } from "@/routes/section";

/** The CRM. It has its own shell and its own menu. */
export const salesDeskRoutes: RouteObject = {
  lazy: page(() => import("@/components/layout/SalesDeskShell")),
  children: [
    section(SECTIONS.desk, [
      {
        index: true,
        lazy: page(() => import("@/pages/desk/DeskDashboardPage")),
      },
    ]),
    section(SECTIONS.pipeline, [
      { index: true, lazy: page(() => import("@/pages/desk/PipelinePage")) },
      { path: ":id", lazy: page(() => import("@/pages/desk/DealPage")) },
    ]),
    {
      // The address of a deal in the plan of the redesign.
      path: "/desk/deals/:id?",
      lazy: page(() => import("@/pages/desk/MovedDealPage")),
    },
    section(SECTIONS.companies, [
      { index: true, lazy: page(() => import("@/pages/desk/CompaniesPage")) },
      {
        path: ":id",
        lazy: page(() => import("@/pages/desk/CompanyPage")),
        children: [
          { index: true, lazy: page(() => import("@/pages/desk/CompanyHome")) },
          guarded(SECTIONS.pipeline, [
            {
              path: "deals",
              lazy: page(() => import("@/pages/desk/CompanyDeals")),
            },
          ]),
          guarded(SECTIONS.deskQuotes, [
            {
              path: "quotes",
              lazy: page(() => import("@/pages/desk/CompanyQuotes")),
            },
          ]),
          guarded(SECTIONS.onboarding, [
            {
              path: "onboarding",
              lazy: page(() => import("@/pages/desk/CompanyOnboarding")),
            },
          ]),
          guarded(SECTIONS.future, [
            {
              path: "future",
              lazy: page(() => import("@/pages/desk/CompanyFuture")),
            },
          ]),
          {
            path: "activity",
            lazy: page(() => import("@/pages/desk/CompanyActivity")),
          },
        ],
      },
    ]),
    section(SECTIONS.future, [
      { index: true, lazy: page(() => import("@/pages/desk/FuturePage")) },
    ]),
    section(SECTIONS.deskQuotes, [
      { index: true, lazy: page(() => import("@/pages/desk/QuotesPage")) },
      // A quote is written from the catalogue.
      guarded(SECTIONS.products, [
        { path: "new", lazy: page(() => import("@/pages/desk/NewQuotePage")) },
      ]),
      { path: ":id", lazy: page(() => import("@/pages/desk/QuotePage")) },
      {
        path: ":id/edit",
        lazy: page(() => import("@/pages/desk/EditQuotePage")),
      },
    ]),
    section(SECTIONS.products, [
      { index: true, lazy: page(() => import("@/pages/desk/ProductsPage")) },
    ]),
    section(SECTIONS.onboarding, [
      { index: true, lazy: page(() => import("@/pages/desk/OnboardingsPage")) },
      { path: ":id", lazy: page(() => import("@/pages/desk/OnboardingPage")) },
    ]),
  ],
};
