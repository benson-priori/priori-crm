import { useWatch, type UseFormReturn } from "react-hook-form";

import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { countries } from "@/lib/countries";
import { currencyName } from "@/lib/currencies";
import { withCurrent } from "@/lib/settings/options";
import {
  CATEGORY_OPTIONS,
  termOptions,
  type VendorForm,
  type VendorValues,
} from "@/lib/vendors/form";
import { useOrganisation } from "@/providers/organisation-context";

type Form = UseFormReturn<VendorForm, unknown, VendorValues>;

/** Who they are: what adding one from an order or expense asks for too. */
export function VendorBasics({ form }: { form: Form }) {
  return (
    <div className="flex flex-col gap-4">
      <FormField form={form} name="vendorName" label="Vendor name" required>
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FieldGrid>
        <FormField
          form={form}
          name="email"
          label="Email"
          hint="Orders and statements are emailed here"
        >
          {(control) => <Input {...control} type="email" autoComplete="off" />}
        </FormField>
        <FormField form={form} name="phonePrimary" label="Phone">
          {(control) => <Input {...control} type="tel" autoComplete="off" />}
        </FormField>
      </FieldGrid>
    </div>
  );
}

/** How they are paid, and what an expense from them starts with. */
export function VendorBilling({
  form,
  isNew,
}: {
  form: Form;
  isNew: boolean;
}) {
  const { context } = useOrganisation();
  const [currency, terms] = useWatch({
    control: form.control,
    name: ["currency", "paymentTermsDays"],
  });
  const currencies = context.currencies.map((code) => ({
    value: code,
    label: `${code}, ${currencyName(code)}`,
  }));
  return (
    <FieldGrid columns={3}>
      <FormField
        form={form}
        name="currency"
        label="Currency"
        hint={
          isNew
            ? "Their orders and expenses are all in it."
            : "Locked after the first order or expense."
        }
        required
      >
        {(control) => (
          <Select {...control}>
            <Options options={withCurrent(currencies, currency)} />
          </Select>
        )}
      </FormField>
      <FormField form={form} name="paymentTermsDays" label="Payment terms">
        {(control) => (
          <Select {...control}>
            <option value="">As in Settings</option>
            <Options options={termOptions(terms)} />
          </Select>
        )}
      </FormField>
      <FormField
        form={form}
        name="category"
        label="Category"
        hint="Their expenses start with it"
      >
        {(control) => (
          <Select {...control}>
            <Options options={CATEGORY_OPTIONS} />
          </Select>
        )}
      </FormField>
    </FieldGrid>
  );
}

export function VendorMore({ form }: { form: Form }) {
  return (
    <div className="flex flex-col gap-4">
      <FieldGrid>
        <FormField form={form} name="taxIdPin" label="KRA PIN or tax number">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="vatNumber" label="VAT number">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="phoneSecondary" label="Second phone">
          {(control) => <Input {...control} type="tel" autoComplete="off" />}
        </FormField>
        <FormField form={form} name="website" label="Website">
          {(control) => (
            <Input {...control} inputMode="url" autoComplete="off" />
          )}
        </FormField>
        <FormField form={form} name="address" label="Address">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="city" label="City">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="country" label="Country">
          {(control) => (
            <Select {...control}>
              <option value="">Not set</option>
              <Options options={countries()} />
            </Select>
          )}
        </FormField>
      </FieldGrid>
      <FormField form={form} name="notes" label="Note" hint="Only for your team">
        {(control) => <Textarea {...control} rows={3} />}
      </FormField>
    </div>
  );
}
