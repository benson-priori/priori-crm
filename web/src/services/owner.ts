/** The organisation as it appears on its documents, its logo, and the ones the person runs. */
import { apiFile, apiGet, apiSend } from "@/lib/api";
import { fileBody } from "@/lib/files";
import type { Schema } from "@/lib/schema";

export type OwnerProfile = Schema<"OwnerProfileResponse">;
export type OwnerProfileUpdate = Schema<"OwnerProfileUpdate">;
export type OrganisationDetails = Schema<"OrganisationDetails">;
export type ModuleState = Schema<"ModuleSettingState">;

export const getOwnerProfile = (signal?: AbortSignal) =>
  apiGet<OwnerProfile>("owner", undefined, signal);

export const saveOwnerProfile = (
  changes: Pick<OwnerProfileUpdate, "fullName"> & Partial<OwnerProfileUpdate>
) => apiSend<OwnerProfile>("PUT", "owner", changes);

/** The logo needs the sign-in, so it cannot be a plain image address. */
export const getOwnerLogo = (version: string, signal?: AbortSignal) =>
  apiFile("owner/logo", { v: version }, signal);

export const uploadLogo = (file: File) =>
  apiSend<OwnerProfile>("PUT", "owner/logo", fileBody(file));

export const removeLogo = () => apiSend<OwnerProfile>("DELETE", "owner/logo");

export const getModules = async (signal?: AbortSignal) =>
  (await apiGet<Schema<"ModuleSettingsResponse">>("owner/modules", undefined, signal))
    .modules;

/* Organisations the person is an admin of */

const ORGANISATIONS = "owner/organisations";

export const getOrganisations = (signal?: AbortSignal) =>
  apiGet<OrganisationDetails[]>(ORGANISATIONS, undefined, signal);

export const getOrganisationLogo = (
  id: string,
  version: string,
  signal?: AbortSignal
) => apiFile(`${ORGANISATIONS}/${id}/logo`, { v: version }, signal);

export const addOrganisation = (name: string) =>
  apiSend<Schema<"OrganisationSummary">>("POST", ORGANISATIONS, {
    name,
  } satisfies Schema<"OrganisationSelfCreate">);

export const removeOrganisation = (id: string) =>
  apiSend<undefined>("DELETE", `${ORGANISATIONS}/${id}`);
