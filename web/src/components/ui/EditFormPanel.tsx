import { Lock } from "lucide-react";
import type { ReactNode } from "react";
import type { FieldValues } from "react-hook-form";

import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import type { EditForm } from "@/hooks/useEditForm";
import { cn } from "@/lib/cn";

/**
 * The form of a page that edits something in place (`useEditForm`): its
 * cards, and a bar with Save that stays in view while there are changes.
 */
export function EditFormPanel<Values extends FieldValues, Output>({
  edit,
  readOnly,
  note,
  children,
}: {
  edit: EditForm<Values, Output>;
  /** Why this person can only look. Locks every field. */
  readOnly?: string | undefined;
  /** An optional line about the change, kept in the history. */
  note?: { value: string; onChange: (note: string) => void };
  children: ReactNode;
}) {
  const { isDirty, isSubmitting, errors } = edit.form.formState;
  return (
    <form noValidate onSubmit={edit.submit} className="flex flex-col gap-4">
      {readOnly && (
        <p className="flex items-center gap-2 rounded-button bg-info-bg px-3 py-2.5 text-sm text-info">
          <Lock size={14} aria-hidden className="shrink-0" />
          {readOnly}
        </p>
      )}
      <fieldset
        disabled={readOnly !== undefined}
        className="flex min-w-0 flex-col gap-4"
      >
        {children}
      </fieldset>
      {!readOnly && (
        <div
          className={cn(
            "flex flex-col gap-3 rounded-card bg-surface px-5 py-3.5 shadow-card",
            isDirty && "sticky bottom-3 z-10 shadow-float ring-1 ring-line-2"
          )}
        >
          <FormError message={errors.root?.message} />
          <div className="flex flex-wrap items-center justify-end gap-2">
            {note && isDirty ? (
              <Input
                aria-label="Note about this change, optional"
                placeholder="Note for the history (optional)"
                maxLength={500}
                value={note.value}
                onChange={(event) => note.onChange(event.target.value)}
                className="me-auto max-w-80 max-sm:max-w-none"
              />
            ) : (
              <p role="status" className="me-auto text-sm text-muted">
                {isDirty ? "You have unsaved changes." : "Everything is saved."}
              </p>
            )}
            <Button
              onClick={edit.discard}
              disabled={!isDirty || isSubmitting}
              className="max-sm:grow"
            >
              Discard
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={!isDirty}
              pending={isSubmitting}
              className="max-sm:grow"
            >
              Save changes
            </Button>
          </div>
        </div>
      )}
    </form>
  );
}
