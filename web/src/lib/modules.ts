/** The parts of the app that can be switched on and off, in words. */
import type { Schema } from "./schema.ts";

// Every module of the contract, so a new one fails the build until it has a
// name. They are listed in this order, as in the menus.
const NAMES: Record<Schema<"ModuleKey">, string> = {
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
  owner: "Settings",
  auth: "Signing in",
  health: "System checks",
};

/** A module newer than this build still shows, as the API wrote it. */
export const moduleName = (key: string): string =>
  Object.hasOwn(NAMES, key) ? NAMES[key as keyof typeof NAMES] : key;

/** In the order of the menus, and one without a name at the end. */
export function inMenuOrder<T extends { moduleKey: string }>(
  modules: readonly T[]
): T[] {
  const order = Object.keys(NAMES);
  const place = ({ moduleKey }: T) => {
    const at = order.indexOf(moduleKey);
    return at === -1 ? order.length : at;
  };
  return modules.toSorted((a, b) => place(a) - place(b));
}
