import { useState } from "react";
import type { FieldValues } from "react-hook-form";
import type { ZodType } from "zod";

import { useEditForm, type EditForm } from "@/hooks/useEditForm";
import { changedFields, settingsField } from "@/lib/settings/changes";
import type { SettingsKey, SettingsValue } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";
import { saveSettings } from "@/services/settings";

/** Save what differs between `before` and `values` in a section, if anything does. */
export function useSaveSettings() {
  const { settings, onSaved } = useSettings();
  return async <K extends SettingsKey>(
    key: K,
    before: Partial<SettingsValue<K>>,
    values: Partial<SettingsValue<K>>,
    note: string
  ): Promise<SettingsValue<K>> => {
    const changes = changedFields<Partial<SettingsValue<K>>>(before, values);
    if (Object.keys(changes).length === 0) return settings.sections[key].value;
    const next = await saveSettings(key, changes, note.trim() || null);
    onSaved(next);
    return next.value;
  };
}

export interface SettingsFormState<Input extends FieldValues, Output>
  extends EditForm<Input, Output> {
  canEdit: boolean;
  note: string;
  setNote: (note: string) => void;
}

/**
 * The form of one settings section, or of some of its fields. Give the
 * form's fields the names the API uses, so refusals land beside them.
 * `toValue` turns the form back into settings; only what changed is sent.
 */
export function useSettingsForm<
  K extends SettingsKey,
  Input extends FieldValues,
  Output,
>(
  key: K,
  {
    schema,
    toForm,
    toValue,
  }: {
    schema: ZodType<Output, Input>;
    toForm: (value: SettingsValue<K>) => Input;
    toValue: (
      values: Output,
      opened: SettingsValue<K>
    ) => Partial<SettingsValue<K>>;
  }
): SettingsFormState<Input, Output> {
  const { settings } = useSettings();
  const save = useSaveSettings();
  const section = settings.sections[key];
  const [note, setNote] = useState("");

  const edit = useEditForm<SettingsValue<K>, Input, Output>({
    saved: section.value,
    toForm,
    schema,
    rename: settingsField,
    save: async (values, opened) => {
      // Compared as the form writes it, so "130.50" left as "130.5" is no change.
      const untouched = schema.safeParse(toForm(opened));
      const before = untouched.success ? toValue(untouched.data, opened) : opened;
      const next = await save(key, before, toValue(values, opened), note);
      setNote("");
      return next;
    },
  });
  return { ...edit, canEdit: section.canEdit, note, setNote };
}
