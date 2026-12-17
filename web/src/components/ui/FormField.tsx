import type { ReactNode } from "react";
import type {
  FieldValues,
  Path,
  UseFormRegisterReturn,
  UseFormReturn,
} from "react-hook-form";

import { Field, type ControlProps, type FieldProps } from "@/components/ui/Field";

/**
 * A Field tied to a react-hook-form form: its label, error and registration.
 *
 *   <FormField form={form} name="city" label="City">
 *     {(control) => <Input {...control} />}
 *   </FormField>
 */
export function FormField<Input extends FieldValues, Output>({
  form,
  name,
  children,
  ...field
}: {
  form: UseFormReturn<Input, unknown, Output>;
  name: Path<Input>;
  children: (
    control: ControlProps & UseFormRegisterReturn<Path<Input>>
  ) => ReactNode;
} & Omit<FieldProps, "children" | "error">) {
  const { error } = form.getFieldState(name, form.formState);
  return (
    <Field {...field} error={error?.message}>
      {(control) => children({ ...control, ...form.register(name) })}
    </Field>
  );
}
