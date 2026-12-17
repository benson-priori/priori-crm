/** The signed-in person's own name, picture and preferences. */
import { z } from "zod";

import { apiFile, apiGet, apiSend } from "@/lib/api";
import { fileBody } from "@/lib/files";
import type { Schema } from "@/lib/schema";

const value = z.object({
  locale: z.string().nullable(),
  timeZone: z.string().nullable(),
  clock: z.enum(["organisation", "12h", "24h"]),
  textSize: z.number(),
  reducedMotion: z.boolean(),
  density: z.enum(["comfortable", "compact"]),
  rowsPerPage: z.number(),
  landingPage: z.string(),
  defaultOrganisationId: z.string().nullable(),
  notifyDealAssigned: z.boolean(),
  notifyInvoiceOverdue: z.boolean(),
});

const organisation = z.object({ locale: z.string(), timeZone: z.string() });

export type Preferences = z.infer<typeof value>;

export interface PreferencesState {
  value: Preferences;
  /** What the organisation uses, and whether it lets people choose their own. */
  organisation: z.infer<typeof organisation>;
  locked: Schema<"PreferenceLocks">;
  landingPages: string[];
}

type Raw = Schema<"PreferencesResponse">;

const read = (raw: Raw): PreferencesState => ({
  value: value.parse(raw.value),
  organisation: organisation.parse(raw.organisation),
  locked: raw.locked,
  landingPages: raw.landingPages,
});

export const getPreferences = async (signal?: AbortSignal) =>
  read(await apiGet<Raw>("me/preferences", undefined, signal));

export const savePreferences = async (changes: Partial<Preferences>) =>
  read(
    await apiSend<Raw>("PUT", "me/preferences", {
      value: changes,
    } satisfies Schema<"PreferencesUpdate">)
  );

export const saveProfile = (profile: Schema<"ProfileUpdate">) =>
  apiSend<Schema<"SessionContext">>("PUT", "me/profile", profile);

export const uploadAvatar = (file: File) =>
  apiSend<unknown>("PUT", "me/avatar", fileBody(file));

export const removeAvatar = () => apiSend<unknown>("DELETE", "me/avatar");

export const getAvatar = (version: string, signal?: AbortSignal) =>
  apiFile("me/avatar", { v: version }, signal);
