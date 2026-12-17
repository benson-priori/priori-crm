/** The organisation's settings, their history and the app icon. */
import { apiFile, apiGet, apiSend } from "@/lib/api";
import { fileBody } from "@/lib/files";
import type { Schema } from "@/lib/schema";
import {
  readSection,
  SECTION_VALUES,
  type SettingsKey,
  type SettingsSection,
  type SettingsValue,
} from "@/lib/settings/values";

export type SettingsSections = { [K in SettingsKey]: SettingsSection<K> };

export interface OrganisationSettings {
  sections: SettingsSections;
  hasIcon: boolean;
}

type Raw = Schema<"SettingsResponse">;

function read(raw: Raw): OrganisationSettings {
  const keys = Object.keys(SECTION_VALUES) as SettingsKey[];
  const sections = keys.map((key) => {
    const found = raw.sections.find((section) => section.key === key);
    if (!found) throw new Error(`The API has no settings section ${key}`);
    return [key, readSection(key, found)];
  });
  return {
    sections: Object.fromEntries(sections) as SettingsSections,
    hasIcon: raw.hasIcon,
  };
}

export const getSettings = async (signal?: AbortSignal) =>
  read(await apiGet<Raw>("settings", undefined, signal));

/** Save the fields that changed. The note is kept with them in the history. */
export async function saveSettings<K extends SettingsKey>(
  key: K,
  changes: Partial<SettingsValue<K>>,
  note: string | null
): Promise<SettingsSection<K>> {
  const body = {
    value: changes,
    note,
  } satisfies Schema<"SettingsSectionUpdate">;
  return readSection(
    key,
    await apiSend<Schema<"SettingsSectionState">>("PUT", `settings/${key}`, body)
  );
}

export type HistoryPage = Schema<"SettingsHistoryPage">;

export const getSettingsHistory = (page: number, signal?: AbortSignal) =>
  apiGet<HistoryPage>("settings/history", { page, perPage: 25 }, signal);

export function uploadIcon(file: File) {
  return apiSend<unknown>("PUT", "settings/branding/icon", fileBody(file));
}

export const removeIcon = () =>
  apiSend<unknown>("DELETE", "settings/branding/icon");

export const getIcon = (version: string, signal?: AbortSignal) =>
  apiFile("settings/branding/icon", { v: version }, signal);
