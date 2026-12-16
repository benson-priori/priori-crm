import { useWatch, type UseFormReturn } from "react-hook-form";

import { FieldGrid, Fieldset } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Radio, Select } from "@/components/ui/Inputs";
import { countries } from "@/lib/countries";
import { currencyName } from "@/lib/currencies";
import {
  INDUSTRIES,
  termDays,
  type CustomerForm,
  type CustomerValues,
} from "@/lib/customers/form";
import { withCurrent } from "@/lib/settings/options";
import { PAYMENT_TERMS } from "@/lib/settings/values";
import { useOrganisation } from "@/providers/organisation-context";

type Form = UseFormReturn<CustomerForm, unknown, CustomerValues>;

/** Who they are: what adding one from a quote or invoice asks for. */
export function CustomerBasics({ form }: { form: Form }) {
  const type = useWatch({ control: form.control, name: "customerType" });
  const business = type === "business";
  return (
    <div className="flex flex-col gap-4">
      <Fieldset legend="This customer is">
        <div className="flex flex-wrap gap-5">
          <Radio
            {...form.register("customerType")}
            value="business"
            label="A business"
          />
          <Radio
            {...form.register("customerType")}
            value="individual"
            label="A person"
          />
        </div>
      </Fieldset>
      {business && (
        <FormField form={form} name="companyName" label="Company name" required>
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
      )}
      <FieldGrid>
        <FormField
          form={form}
          name="firstName"
          label={business ? "Contact's first name" : "First name"}
          required={!business}
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField
          form={form}
          name="lastName"
          label={business ? "Contact's last name" : "Last name"}
          required={!business}
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField
          form={form}
          name="email"
          label="Email"
          hint="Quotes and invoices are emailed here"
        >
          {(control) => <Input {...control} type="email" autoComplete="off" />}
        </FormField>
        <FormField form={form} name="phone" label="Phone" required={!business}>
          {(control) => <Input {...control} type="tel" autoComplete="off" />}
        </FormField>
      </FieldGrid>
    </div>
  );
}

export function CustomerAddress({ form }: { form: Form }) {
  return (
    <FieldGrid>
      <FormField form={form} name="address" label="Address">
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FormField form={form} name="address2" label="Address, second line">
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FormField form={form} name="city" label="City">
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FormField form={form} name="postalCode" label="Postal code">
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
  );
}

export function CustomerBusiness({ form }: { form: Form }) {
  return (
    <FieldGrid columns={3}>
      <FormField form={form} name="vatNumber" label="KRA PIN or tax number">
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FormField form={form} name="industry" label="Industry">
        {(control) => (
          <Select {...control}>
            <option value="">Not set</option>
            <Options
              options={INDUSTRIES.map((value) => ({ value, label: value }))}
            />
          </Select>
        )}
      </FormField>
      <FormField form={form} name="website" label="Website">
        {(control) => <Input {...control} inputMode="url" autoComplete="off" />}
      </FormField>
    </FieldGrid>
  );
}

/** Their own currency. A new customer's terms in it can be given as well. */
export function CustomerBilling({
  form,
  isNew,
}: {
  form: Form;
  isNew: boolean;
}) {
  const { context } = useOrganisation();
  const currency = useWatch({ control: form.control, name: "currency" });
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
            ? "Their own. They can be billed in others too."
            : "It stays as it is once they have a quote or an invoice."
        }
        required
      >
        {(control) => (
          <Select {...control}>
            <Options options={withCurrent(currencies, currency)} />
          </Select>
        )}
      </FormField>
      {isNew && (
        <>
          <FormField form={form} name="paymentTermsDays" label="Payment terms">
            {(control) => (
              <Select {...control}>
                <option value="">As in Settings</option>
                {PAYMENT_TERMS.map((terms) => (
                  <option key={terms} value={termDays(terms)}>
                    {terms}
                  </option>
                ))}
              </Select>
            )}
          </FormField>
          <FormField
            form={form}
            name="creditLimit"
            label={`Credit limit (${currency})`}
            hint="Empty uses the one in Settings. 0 is no limit."
          >
            {(control) => (
              <Input {...control} inputMode="decimal" className="figures" />
            )}
          </FormField>
        </>
      )}
    </FieldGrid>
  );
}
