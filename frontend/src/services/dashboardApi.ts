/**
 * Dashboard API service (GET /dashboard).
 *
 * Types come from the generated OpenAPI contract. The figures equal the
 * reports for the same period and currency. `financials` is null for members,
 * who may not view the financial reports.
 */

import { apiGet } from "@/lib/api";
import type { Schema } from "@/lib/apiTypes";
import { DEFAULT_CURRENCY } from "@/lib/constants";
import { buildPeriodParams, type PeriodFilter } from "@/services/statementsApi";

export type Dashboard = Schema<"DashboardResponse">;
export type KeyFigure = Schema<"KeyFigure">;

export function getDashboard(
  period: PeriodFilter,
  currency: string = DEFAULT_CURRENCY,
) {
  return apiGet<Dashboard>("dashboard", buildPeriodParams(period, currency));
}
