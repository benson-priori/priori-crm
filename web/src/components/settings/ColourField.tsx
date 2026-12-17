import type { FieldValues, Path, UseFormReturn } from "react-hook-form";

import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { isHexColour } from "@/lib/colours";

/** A colour as text, with the browser's colour picker beside it. */
export function ColourField<Values extends FieldValues, Output>({
  form,
  name,
  label,
  hint,
  value,
  onPick,
}: {
  form: UseFormReturn<Values, unknown, Output>;
  name: Path<Values>;
  label: string;
  hint: string;
  value: string;
  onPick: (colour: string) => void;
}) {
  return (
    <FormField form={form} name={name} label={label} hint={hint}>
      {(control) => (
        <div className="flex gap-2">
          <input
            type="color"
            aria-label={`Pick the ${label.toLowerCase()}`}
            value={isHexColour(value) ? value.trim() : "#000000"}
            onChange={(event) => onPick(event.target.value)}
            className="h-9.5 w-11 shrink-0 rounded-button border border-line-2 bg-surface p-1 disabled:cursor-not-allowed"
          />
          <Input {...control} spellCheck={false} maxLength={7} className="figures" />
        </div>
      )}
    </FormField>
  );
}
