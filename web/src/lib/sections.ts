/**
 * Every area of the app: its address, name, icon, and who it is offered to.
 * The menus and the routes are both built from this.
 */
import {
  ArrowLeftRight,
  Boxes,
  Building2,
  ChartNoAxesColumn,
  ClipboardList,
  Clock,
  FileText,
  Filter,
  Flag,
  HandCoins,
  House,
  ListChecks,
  Package,
  Receipt,
  ReceiptText,
  Settings,
  ShoppingBag,
  ShoppingCart,
  SlidersHorizontal,
  Store,
  Target,
  Users,
  type LucideIcon,
} from "lucide-react";

import type { Role } from "@/lib/roles";
import type { Schema } from "@/lib/schema";

export type Module = Schema<"ModuleKey">;

export interface Access {
  /** All of these must be switched on for the organisation. */
  modules?: readonly Module[];
  /** The lowest role that may open it. Everyone when left out. */
  role?: Role;
}

export interface Section extends Access {
  path: string;
  label: string;
  icon: LucideIcon;
}

const section = (
  path: string,
  label: string,
  icon: LucideIcon,
  modules: readonly Module[] = [],
  role: Role = "member"
): Section => ({ path, label, icon, modules, role });

/** Where switching organisation goes, and a landing page that is not available. */
export const HOME = "/dashboard";

export const SECTIONS = {
  dashboard: section(HOME, "Dashboard", House),
  customers: section("/customers", "Customers", Users, ["customers"]),
  quotes: section("/quotes", "Quotes", FileText, ["quotes"]),
  invoices: section("/invoices", "Invoices", ReceiptText, ["invoices"]),
  payments: section("/payments", "Payments", HandCoins, ["invoices"]),
  vendors: section("/vendors", "Vendors", Store, ["vendors"]),
  expenses: section("/expenses", "Expenses", Receipt, ["expenses"]),
  purchaseOrders: section("/purchase-orders", "Purchase Orders", Package, ["purchase_orders"]),
  incomeStatement: section("/income-statement", "Income Statement", FileText, ["statements"], "manager"),
  cashflow: section("/cashflow", "Cashflow", ArrowLeftRight, ["statements"], "manager"),
  salesReport: section("/reports/sales", "Sales Report", ShoppingBag, ["reports"], "manager"),
  purchasesReport: section("/reports/purchases", "Purchases Report", ShoppingCart, ["reports"], "manager"),
  taxReport: section("/reports/taxes", "Tax Report", ClipboardList, ["reports"], "manager"),
  settings: section("/settings", "Settings", Settings, [], "manager"),
  organisations: section("/settings/organisations", "Organisations", Building2, [], "admin"),
  preferences: section("/preferences", "My preferences", SlidersHorizontal),

  /** The way into the Sales Desk, and its name. */
  salesDesk: section("/desk", "Sales Desk", Target, ["sales_desk"]),
  /** The same page, as its own shell calls it. */
  desk: section("/desk", "Dashboard", House, ["sales_desk"]),
  pipeline: section("/desk/pipeline", "Pipeline", Filter, ["sales_desk", "deals"]),
  companies: section("/desk/companies", "Companies", Building2, ["sales_desk"]),
  future: section("/desk/future", "Future pipeline", Clock, ["sales_desk", "nurture"]),
  deskQuotes: section("/desk/quotes", "Quotes & pricing", FileText, ["sales_desk", "deals"]),
  products: section("/desk/products", "Products", Boxes, ["sales_desk", "products"]),
  onboarding: section("/desk/onboarding", "Onboarding", Flag, ["sales_desk", "onboarding"]),
} satisfies Record<string, Section>;

/** The list of organisations, with the form to add one open. */
export const ADD_ORGANISATION = `${SECTIONS.organisations.path}?add=1`;

export type SectionKey = keyof typeof SECTIONS;

export interface NavGroup {
  /** A group without a name shows its links on their own. */
  label?: string;
  icon?: LucideIcon;
  sections: readonly SectionKey[];
}

export const BUSINESS_CENTRAL_NAV: readonly NavGroup[] = [
  { sections: ["dashboard"] },
  { label: "Income / Sales", icon: ShoppingBag, sections: ["customers", "quotes", "invoices", "payments"] },
  { label: "Purchases", icon: ShoppingCart, sections: ["vendors", "expenses", "purchaseOrders"] },
  { label: "Statements", icon: ListChecks, sections: ["incomeStatement", "cashflow"] },
  { label: "Reports", icon: ChartNoAxesColumn, sections: ["salesReport", "purchasesReport", "taxReport"] },
  { sections: ["salesDesk", "settings"] },
];

export const SALES_DESK_NAV: readonly NavGroup[] = [
  {
    sections: ["desk", "pipeline", "companies", "future", "deskQuotes", "products", "onboarding"],
  },
];

/** The landing pages in "My preferences" that have another address here. */
const LANDING: Record<string, SectionKey> = {
  "/sales-desk": "salesDesk",
  "/reports": "salesReport",
};

export function landingSection(landingPage: string): Section {
  const key = LANDING[landingPage];
  return key
    ? SECTIONS[key]
    : (Object.values(SECTIONS).find(({ path }) => path === landingPage) ??
        SECTIONS.dashboard);
}
