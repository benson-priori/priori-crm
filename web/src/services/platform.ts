/** What only the platform operator can do: organisations, their modules, the trail. */
import { apiGet, apiSend } from "@/lib/api";
import type { Schema } from "@/lib/schema";
import type { ModuleState } from "@/services/owner";

export type PlatformOrganisation = Schema<"PlatformOwnerSummary">;

const OWNERS = "platform/owners";

export const getPlatformOrganisations = async (signal?: AbortSignal) =>
  (await apiGet<Schema<"PlatformOwnersResponse">>(OWNERS, undefined, signal))
    .owners;

export const createPlatformOrganisation = (
  organisation: Schema<"OrganisationCreate">
) => apiSend<PlatformOrganisation>("POST", OWNERS, organisation);

export const updatePlatformOrganisation = (
  id: string,
  changes: Schema<"OrganisationUpdate">
) => apiSend<PlatformOrganisation>("PATCH", `${OWNERS}/${id}`, changes);

export const getPlatformModules = async (id: string, signal?: AbortSignal) =>
  (
    await apiGet<Schema<"ModuleSettingsResponse">>(
      `${OWNERS}/${id}/modules`,
      undefined,
      signal
    )
  ).modules;

export const setPlatformModule = (id: string, key: string, enabled: boolean) =>
  apiSend<ModuleState>("PATCH", `${OWNERS}/${id}/modules/${key}`, {
    enabled,
  } satisfies Schema<"ModuleSettingUpdate">);

export const getPlatformHistory = (
  query: { organisationId: string | undefined; page: number; perPage: number },
  signal?: AbortSignal
) => apiGet<Schema<"PlatformAuditPage">>("platform/audit", query, signal);
