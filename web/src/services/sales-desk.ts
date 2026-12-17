/** The Sales Desk. */
import { apiGet, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Rep = Schema<"PersonResponse">;

export type Notifications = Schema<"SalesDeskNotificationsResponse">;

/** What needs attention, for the numbers in the menu. */
export const getNotifications = (signal?: AbortSignal) =>
  apiGet<Notifications>("sales-desk/notifications", undefined, signal);

export type DeskDashboard = Schema<"SalesDeskDashboardResponse">;

/** How selling goes, in one currency. */
export const getDeskDashboard = (query: Query, signal?: AbortSignal) =>
  apiGet<DeskDashboard>("sales-desk/dashboard", query, signal);

/** The people deals can belong to. */
export const getReps = (signal?: AbortSignal) =>
  apiGet<Rep[]>("sales-desk/reps", undefined, signal);
