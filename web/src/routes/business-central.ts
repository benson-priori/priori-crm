import type { RouteObject } from "react-router-dom";

import { SECTIONS } from "@/lib/sections";
import { page } from "@/routes/lazy";
import { guarded, section } from "@/routes/section";
import { settingsRoutes } from "@/routes/settings";

/** Accounting. Each step of the plan gives its sections their pages here. */
export const businessCentralRoutes: RouteObject = {
  lazy: page(() => import("@/components/layout/BusinessCentralShell")),
  children: [
    section(SECTIONS.dashboard, [
      {
        index: true,
        lazy: page(() => import("@/pages/dashboard/DashboardPage")),
      },
    ]),
    section(SECTIONS.customers, [
      { index: true, lazy: page(() => import("@/pages/customers/CustomersPage")) },
      { path: "new", lazy: page(() => import("@/pages/customers/NewCustomerPage")) },
      {
        path: ":id/edit",
        lazy: page(() => import("@/pages/customers/EditCustomerPage")),
      },
      {
        path: ":id",
        lazy: page(() => import("@/pages/customers/CustomerPage")),
        children: [
          {
            index: true,
            lazy: page(() => import("@/pages/customers/CustomerOverview")),
          },
          guarded(SECTIONS.quotes, [
            {
              path: "quotes",
              lazy: page(() => import("@/pages/customers/CustomerQuotes")),
            },
          ]),
          guarded(SECTIONS.invoices, [
            {
              path: "invoices",
              lazy: page(() => import("@/pages/customers/CustomerInvoices")),
            },
            {
              path: "payments",
              lazy: page(() => import("@/pages/customers/CustomerPayments")),
            },
            {
              path: "statement",
              lazy: page(() => import("@/pages/customers/CustomerStatement")),
            },
          ]),
        ],
      },
    ]),
    section(SECTIONS.quotes, [
      { index: true, lazy: page(() => import("@/pages/quotes/QuotesPage")) },
      { path: ":id", lazy: page(() => import("@/pages/quotes/QuotePage")) },
      guarded(SECTIONS.customers, [
        { path: "new", lazy: page(() => import("@/pages/quotes/NewQuotePage")) },
        { path: ":id/edit", lazy: page(() => import("@/pages/quotes/EditQuotePage")) },
      ]),
    ]),
    section(SECTIONS.invoices, [
      { index: true, lazy: page(() => import("@/pages/invoices/InvoicesPage")) },
      { path: ":id", lazy: page(() => import("@/pages/invoices/InvoicePage")) },
      guarded(SECTIONS.customers, [
        { path: "new", lazy: page(() => import("@/pages/invoices/NewInvoicePage")) },
        { path: ":id/edit", lazy: page(() => import("@/pages/invoices/EditInvoicePage")) },
      ]),
    ]),
    section(SECTIONS.payments, [
      { index: true, lazy: page(() => import("@/pages/payments/PaymentsPage")) },
    ]),
    section(SECTIONS.vendors, [
      { index: true, lazy: page(() => import("@/pages/vendors/VendorsPage")) },
      { path: "new", lazy: page(() => import("@/pages/vendors/NewVendorPage")) },
      {
        path: ":id/edit",
        lazy: page(() => import("@/pages/vendors/EditVendorPage")),
      },
      {
        path: ":id",
        lazy: page(() => import("@/pages/vendors/VendorPage")),
        children: [
          {
            index: true,
            lazy: page(() => import("@/pages/vendors/VendorOverview")),
          },
          guarded(SECTIONS.purchaseOrders, [
            {
              path: "orders",
              lazy: page(() => import("@/pages/vendors/VendorOrdersTab")),
            },
          ]),
          guarded(SECTIONS.expenses, [
            {
              path: "expenses",
              lazy: page(() => import("@/pages/vendors/VendorExpensesTab")),
            },
            {
              path: "payments",
              lazy: page(() => import("@/pages/vendors/VendorPaymentsTab")),
            },
          ]),
          {
            path: "statement",
            lazy: page(() => import("@/pages/vendors/VendorStatement")),
          },
        ],
      },
    ]),
    section(SECTIONS.expenses, [
      { index: true, lazy: page(() => import("@/pages/expenses/ExpensesPage")) },
      { path: ":id", lazy: page(() => import("@/pages/expenses/ExpensePage")) },
    ]),
    section(SECTIONS.purchaseOrders, [
      {
        index: true,
        lazy: page(() => import("@/pages/purchase-orders/PurchaseOrdersPage")),
      },
      {
        path: ":id",
        lazy: page(() => import("@/pages/purchase-orders/PurchaseOrderPage")),
      },
      guarded(SECTIONS.vendors, [
        {
          path: "new",
          lazy: page(() => import("@/pages/purchase-orders/NewPurchaseOrderPage")),
        },
        {
          path: ":id/edit",
          lazy: page(() => import("@/pages/purchase-orders/EditPurchaseOrderPage")),
        },
      ]),
    ]),
    section(SECTIONS.incomeStatement, [
      {
        index: true,
        lazy: page(() => import("@/pages/statements/IncomeStatementPage")),
      },
    ]),
    section(SECTIONS.cashflow, [
      {
        index: true,
        lazy: page(() => import("@/pages/statements/CashflowPage")),
      },
    ]),
    section(SECTIONS.salesReport, [
      {
        index: true,
        lazy: page(() => import("@/pages/reports/SalesReportPage")),
      },
      {
        path: "ageing",
        lazy: page(() => import("@/pages/reports/SalesAgeingPage")),
      },
    ]),
    section(SECTIONS.purchasesReport, [
      {
        index: true,
        lazy: page(() => import("@/pages/reports/PurchasesReportPage")),
      },
      {
        path: "ageing",
        lazy: page(() => import("@/pages/reports/PurchasesAgeingPage")),
      },
    ]),
    section(SECTIONS.taxReport, [
      {
        index: true,
        lazy: page(() => import("@/pages/reports/TaxReportPage")),
      },
    ]),
    settingsRoutes,
    section(SECTIONS.preferences, [
      {
        index: true,
        lazy: page(() => import("@/pages/preferences/PreferencesPage")),
      },
    ]),
  ],
};
