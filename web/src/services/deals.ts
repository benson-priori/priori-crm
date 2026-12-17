/** Deals: what is being sold to a company, and what happened on the way. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Deal = Schema<"DealResponse">;
export type DealRow = Schema<"DealSummaryRow">;
export type PipelineSummary = Schema<"DealPipelineSummary">;
export type FollowUp = Schema<"FollowUp">;

export const getDeal = (id: string, signal?: AbortSignal) =>
  apiGet<Deal>(`deals/${id}`, undefined, signal);

/** The counts and totals of the pipeline, in one currency. */
export const getPipelineSummary = (query: Query, signal?: AbortSignal) =>
  apiGet<PipelineSummary>("deals/summary", query, signal);

export interface DealChoice extends Choice {
  deal: DealRow;
}

export const searchOpenDeals = async (
  search: string,
  signal: AbortSignal
): Promise<DealChoice[]> =>
  (
    await apiGet<{ items: DealRow[] }>(
      "deals",
      { search, tab: "open", per_page: 20 },
      signal
    )
  ).items.map((deal) => ({
    id: deal.id,
    label: deal.name,
    detail: `${deal.company.name} · ${deal.deal_number} · ${deal.currency}`,
    deal,
  }));

export const createDeal = (deal: Schema<"DealCreate">) =>
  apiSend<Deal>("POST", "deals", deal);

export const updateDeal = (
  { id, version }: Pick<Deal, "id" | "version">,
  changes: Schema<"DealUpdate">
) =>
  apiSend<Deal>("PUT", `deals/${id}`, changes, { expectedVersion: version });

/** Also removes its draft quotes. */
export const deleteDeal = (id: string) =>
  apiSend<unknown>("DELETE", `deals/${id}`);

export const moveDeal = (id: string, stage: Schema<"DealStage">) =>
  apiSend<Deal>("POST", `deals/${id}/stage`, {
    stage,
  } satisfies Schema<"DealStageRequest">);

export const logActivity = (
  id: string,
  activity: Schema<"DealActivityCreate">
) => apiSend<Deal>("POST", `deals/${id}/activities`, activity);

export const planFollowUp = (id: string, followUp: FollowUp) =>
  apiSend<Deal>("PUT", `deals/${id}/follow-up`, followUp);

export const clearFollowUp = (id: string) =>
  apiSend<Deal>("DELETE", `deals/${id}/follow-up`);

export const closeDeal = (id: string, outcome: Schema<"DealCloseRequest">) =>
  apiSend<Deal>("POST", `deals/${id}/close`, outcome);

export const reopenDeal = (id: string) =>
  apiSend<Deal>("POST", `deals/${id}/reopen`);

/** Out of the pipeline until a day. It waits in the future pipeline. */
export const parkDeal = (id: string, until: Schema<"DealParkRequest">) =>
  apiSend<Deal>("POST", `deals/${id}/park`, until);

export const resumeDeal = (id: string) =>
  apiSend<Deal>("POST", `deals/${id}/resume`);
