/** The parts of the app that can be switched on and off, in words. */
import type { Schema } from "./schema.ts";

// Every module of the contract, so a new one fails the build until it has a name.
const NAMES: Record<Schema<"ModuleKey">, string> = {
  auth: "Signing in",
  owner: "Settings",
  health: "System checks",
  dashboard: "Dashboard",
  customers: "Customers",
  quotes: "Quotes",
  invoices: "Invoices",
  vendors: "Vendors",
  expenses: "Expenses",
  purchase_orders: "Purchase Orders",
  statements: "Statements",
  reports: "Reports",
  sales_desk: "Sales Desk",
  deals: "Sales Desk: deals",
  nurture: "Sales Desk: future pipeline",
  products: "Sales Desk: products",
  onboarding: "Sales Desk: onboarding",
};

/** A module newer than this build still shows, as the API wrote it. */
export const moduleName = (key: string): string =>
  Object.hasOwn(NAMES, key) ? NAMES[key as keyof typeof NAMES] : key;
