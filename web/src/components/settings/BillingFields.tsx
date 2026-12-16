import type { FieldValues, Path, UseFormReturn } from "react-hook-form";

import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { PAYMENT_TERMS, TAX_TREATMENTS } from "@/lib/settings/values";

const choices = (values: readonly string[]) =>
  values.map((value) => ({ value, label: value }));

/** What a new customer billed in one currency starts with. `name` is its place in the form. */
export function BillingFields<Values extends FieldValues, Output>({
  form,
  name,
  currency,
}: {
  form: UseFormReturn<Values, unknown, Output>;
  name: string;
  currency: string;
}) {
  const at = (field: string) => `${name}.${field}` as Path<Values>;
  return (
    <FieldGrid columns={3}>
      <FormField form={form} name={at("paymentTerms")} label="Payment terms">
        {(control) => (
          <Select {...control}>
            <Options options={choices(PAYMENT_TERMS)} />
          </Select>
        )}
      </FormField>
      <FormField form={form} name={at("taxTreatment")} label="Tax">
        {(control) => (
          <Select {...control}>
            <Options options={choices(TAX_TREATMENTS)} />
          </Select>
        )}
      </FormField>
      <FormField
        form={form}
        name={at("creditLimit")}
        label={`Credit limit (${currency})`}
      >
        {(control) => (
          <Input {...control} inputMode="decimal" className="figures" />
        )}
      </FormField>
    </FieldGrid>
  );
}
