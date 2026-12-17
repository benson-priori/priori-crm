/** The Sales Desk. */
import { apiGet } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Rep = Schema<"PersonResponse">;

export type Notifications = Schema<"SalesDeskNotificationsResponse">;

/** What needs attention, for the numbers in the menu. */
export const getNotifications = (signal?: AbortSignal) =>
  apiGet<Notifications>("sales-desk/notifications", undefined, signal);

/** The people deals can belong to. */
export const getReps = (signal?: AbortSignal) =>
  apiGet<Rep[]>("sales-desk/reps", undefined, signal);
