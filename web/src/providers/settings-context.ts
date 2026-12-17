import { createContext, useContext } from "react";

import type { SettingsKey, SettingsSection } from "@/lib/settings/values";
import type { OrganisationSettings } from "@/services/settings";

export interface SettingsContextValue {
  settings: OrganisationSettings;
  /** Show what a save returned, and let the rest of the app follow. */
  onSaved: <K extends SettingsKey>(section: SettingsSection<K>) => void;
  /** Load everything again, after something without an answer of its own. */
  refresh: () => void;
}

export const SettingsContext = createContext<SettingsContextValue | null>(null);

/** The organisation's settings. Only inside the Settings pages. */
export function useSettings(): SettingsContextValue {
  const value = useContext(SettingsContext);
  if (!value) throw new Error("useSettings needs the SettingsLayout");
  return value;
}
