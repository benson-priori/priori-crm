/** The Sales Desk. */
import { apiGet } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Rep = Schema<"PersonResponse">;

/** The people deals can belong to. */
export const getReps = (signal?: AbortSignal) =>
  apiGet<Rep[]>("sales-desk/reps", undefined, signal);
