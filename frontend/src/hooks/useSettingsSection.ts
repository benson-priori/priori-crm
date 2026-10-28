/**
 * Load and save one organisation settings section (Settings › Branding,
 * Colours, Locale and formats).
 *
 * After a save the session context is refreshed, so the change shows on this
 * tab at once; other tabs pick it up from the settings version.
 */

import { useCallback, useEffect, useState } from "react";
import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { useOrganisation } from "@/hooks/organisation-context";
import { ApiError } from "@/lib/api";
import {
  getSettings,
  saveSettingsSection,
  type OrganisationSettings,
  type SectionKey,
  type SectionValues,
  type SettingsSection,
} from "@/services/settingsApi";

export function useSettingsSection<K extends SectionKey>(key: K) {
  const { refresh } = useOrganisation();
  const [settings, setSettings] = useState<OrganisationSettings | null>(null);
  const [section, setSection] = useState<SettingsSection<K> | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Every state update happens after the request settles, never
  // synchronously inside the effect.
  const load = useCallback(async () => {
    try {
      const all = await getSettings();
      setSettings(all);
      setSection((all.sections.find((s) => s.key === key) as SettingsSection<K>) ?? null);
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load settings.");
    } finally {
      setLoading(false);
    }
  }, [key]);

  useEffect(() => {
    void load();
  }, [load]);

  const reload = useCallback(async () => {
    setLoading(true);
    await load();
  }, [load]);

  const save = useCallback(
    async (value: Partial<SectionValues[K]>, note?: string) => {
      const next = await saveSettingsSection(key, value, note);
      setSection(next);
      await refresh();
      return next;
    },
    [key, refresh]
  );

  return { settings, setSettings, section, loading, loadError, save, reload };
}

/**
 * Put a 422's field messages ("value.primary") under the matching form
 * fields. Returns the message to show above the form when none matched.
 */
export function applyFieldErrors<T extends FieldValues>(
  err: unknown,
  setError: UseFormSetError<T>,
  fields: ReadonlyArray<Path<T>>
): string {
  if (!(err instanceof ApiError)) {
    return err instanceof Error ? err.message : "Something went wrong.";
  }
  let matched = false;
  for (const [path, message] of Object.entries(err.fieldErrors)) {
    const field = path.replace(/^value\./, "") as Path<T>;
    if (fields.includes(field)) {
      setError(field, { type: "server", message });
      matched = true;
    }
  }
  return matched ? "" : err.message;
}
