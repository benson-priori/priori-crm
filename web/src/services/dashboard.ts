/** Figures of the whole organisation, for everyone who is signed in. */
import { apiGet, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Dashboard = Schema<"DashboardResponse">;
export type Performance = Schema<"Performance">;

/** What only managers and admins may see is null for anyone else. */
export const getDashboard = (query: Query, signal?: AbortSignal) =>
  apiGet<Dashboard>("dashboard", query, signal);
