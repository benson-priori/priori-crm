import type { FieldValues, Path, UseFormReturn } from "react-hook-form";

import { Fieldset } from "@/components/ui/Field";
import { Radio } from "@/components/ui/Inputs";
import { ROLE_LABELS, type Role } from "@/lib/roles";

const ROLES: readonly { role: Role; can: string }[] = [
  { role: "member", can: "Works with customers, vendors and documents." },
  {
    role: "manager",
    can: "Also sees statements and reports, and changes most settings.",
  },
  {
    role: "admin",
    can: "Everything, including people, payment details and organisations.",
  },
];

/** What someone may do here. The form has a field called "role". */
export function RoleField<Values extends FieldValues & { role: Role }, Output>({
  form,
}: {
  form: UseFormReturn<Values, unknown, Output>;
}) {
  const name = "role" as Path<Values>;
  const { error } = form.getFieldState(name, form.formState);
  return (
    <Fieldset legend="Role" error={error?.message}>
      {ROLES.map(({ role, can }) => (
        <Radio
          key={role}
          value={role}
          label={ROLE_LABELS[role]}
          hint={can}
          {...form.register(name)}
        />
      ))}
    </Fieldset>
  );
}
