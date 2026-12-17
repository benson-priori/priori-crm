import type { FieldErrors, UseFormRegisterReturn } from "react-hook-form";

import { Field, FieldGrid } from "@/components/ui/Field";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { FOLLOW_UP_TYPES } from "@/lib/sales-desk/activities";

interface FollowUpForm {
  date: string;
  type: string;
  note: string;
}

/** When the next contact is, what it is, and what for. */
export function FollowUpFields({
  register,
  errors,
  required = false,
}: {
  /** Ties a field to the form, which can have the three inside another one. */
  register: (name: keyof FollowUpForm) => UseFormRegisterReturn;
  errors: FieldErrors<FollowUpForm> | undefined;
  required?: boolean;
}) {
  return (
    <>
      <FieldGrid>
        <Field label="Date" required={required} error={errors?.date?.message}>
          {(control) => (
            <Input {...control} {...register("date")} type="date" />
          )}
        </Field>
        <Field label="Type" error={errors?.type?.message}>
          {(control) => (
            <Select {...control} {...register("type")}>
              <Options options={FOLLOW_UP_TYPES} />
            </Select>
          )}
        </Field>
      </FieldGrid>
      <Field label="What needs to happen" error={errors?.note?.message}>
        {(control) => (
          <Input {...control} {...register("note")} autoComplete="off" />
        )}
      </Field>
    </>
  );
}
