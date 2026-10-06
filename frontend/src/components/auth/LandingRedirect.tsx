/**
 * Sends "/" to the person's landing page (My preferences › Landing page),
 * or the dashboard when none is set or the chosen module is not enabled.
 */

import { Navigate } from "react-router-dom";

import { useOrganisation } from "@/hooks/organisation-context";

// Landing page -> the module key that must be enabled for it.
const MODULE_FOR: Record<string, string> = {
  "/sales-desk": "sales_desk",
  "/customers": "customers",
  "/quotes": "quotes",
  "/invoices": "invoices",
  "/vendors": "vendors",
  "/expenses": "expenses",
  "/purchase-orders": "purchase_orders",
  "/reports": "reports",
};

export default function LandingRedirect() {
  const { context } = useOrganisation();
  const landing = context?.preferences.landingPage ?? "/dashboard";
  const module = MODULE_FOR[landing];
  const enabled = !module || context?.enabledModules[module] !== false;
  return <Navigate to={enabled ? landing : "/dashboard"} replace />;
}
