import type { ReactNode } from "react";
import type { FieldValues } from "react-hook-form";

import { EditFormPanel } from "@/components/ui/EditFormPanel";
import type { SettingsFormState } from "@/hooks/useSettingsForm";

/** The form of a settings page, from `useSettingsForm`. */
export function SettingsForm<Values extends FieldValues, Output>({
  state,
  changedBy = "an admin",
  children,
}: {
  state: SettingsFormState<Values, Output>;
  /** Who may change it, for the people who may not. */
  changedBy?: string;
  children: ReactNode;
}) {
  const { canEdit, note, setNote } = state;
  return (
    <EditFormPanel
      edit={state}
      readOnly={canEdit ? undefined : `Only ${changedBy} can change this.`}
      note={{ value: note, onChange: setNote }}
    >
      {children}
    </EditFormPanel>
  );
}
