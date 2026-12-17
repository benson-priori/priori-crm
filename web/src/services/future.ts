/** The future pipeline: deals to take up later, and the ones that wait. */
import { apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";
import type { Deal } from "@/services/deals";

export type Planned = Schema<"PlannedDealResponse">;

export const FUTURE = "nurture";

export const getFutureSummary = (query: Query, signal?: AbortSignal) =>
  apiGet<Schema<"PlannedDealSummary">>(`${FUTURE}/summary`, query, signal);

export const createPlanned = (planned: Schema<"PlannedDealInput">) =>
  apiSend<Planned>("POST", FUTURE, planned);

export const updatePlanned = (
  { id, version }: Pick<Planned, "id" | "version">,
  planned: Schema<"PlannedDealInput">
) =>
  apiSend<Planned>("PUT", `${FUTURE}/${id}`, planned, {
    expectedVersion: version,
  });

export const deletePlanned = (id: string) =>
  apiSend<unknown>("DELETE", `${FUTURE}/${id}`);

/** Opens a deal for it, or brings back the parked one it holds. */
export const movePlanned = (id: string) =>
  apiSend<Deal>("POST", `${FUTURE}/${id}/move`);
