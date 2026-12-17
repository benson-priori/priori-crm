/** Getting a company going after a deal is won. */
import { apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Onboarding = Schema<"OnboardingResponse">;
export type OnboardingTask = Schema<"OnboardingTaskResponse">;

export const ONBOARDINGS = "onboardings";

export const getOnboarding = (id: string, signal?: AbortSignal) =>
  apiGet<Onboarding>(`${ONBOARDINGS}/${id}`, undefined, signal);

export const getOnboardingSummary = (query: Query, signal?: AbortSignal) =>
  apiGet<Schema<"OnboardingSummary">>(`${ONBOARDINGS}/summary`, query, signal);

/** The one a won deal started, if it did. */
export const getOnboardingOfDeal = async (
  deal: { id: string; company: { id: string } },
  signal?: AbortSignal
): Promise<Onboarding | null> => {
  const { items } = await apiGet<{ items: Onboarding[] }>(
    ONBOARDINGS,
    { companyId: deal.company.id, tab: "all", per_page: 50 },
    signal
  );
  return items.find((item) => item.deal?.id === deal.id) ?? null;
};

export const startOnboarding = (onboarding: Schema<"OnboardingStart">) =>
  apiSend<Onboarding>("POST", ONBOARDINGS, onboarding);

export const updateOnboarding = (
  { id, version }: Pick<Onboarding, "id" | "version">,
  changes: Schema<"OnboardingUpdate">
) =>
  apiSend<Onboarding>("PATCH", `${ONBOARDINGS}/${id}`, changes, {
    expectedVersion: version,
  });

export const completeOnboarding = (id: string) =>
  apiSend<Onboarding>("POST", `${ONBOARDINGS}/${id}/complete`);

export const reopenOnboarding = (id: string) =>
  apiSend<Onboarding>("POST", `${ONBOARDINGS}/${id}/reopen`);

export const addTask = (id: string, label: string) =>
  apiSend<Onboarding>("POST", `${ONBOARDINGS}/${id}/tasks`, {
    label,
  } satisfies Schema<"OnboardingTaskCreate">);

export const updateTask = (
  id: string,
  taskId: string,
  changes: Schema<"OnboardingTaskUpdate">
) =>
  apiSend<Onboarding>("PATCH", `${ONBOARDINGS}/${id}/tasks/${taskId}`, changes);

export const deleteTask = (id: string, taskId: string) =>
  apiSend<Onboarding>("DELETE", `${ONBOARDINGS}/${id}/tasks/${taskId}`);
