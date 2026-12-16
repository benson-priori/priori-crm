import { useFieldArray } from "react-hook-form";

import { AddCurrency } from "@/components/settings/AddCurrency";
import { CurrencyRow } from "@/components/settings/CurrencyRow";
import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { plainDecimal } from "@/lib/numbers";
import {
  currencyEntry,
  currenciesSchema,
  type CurrenciesInput,
} from "@/lib/settings/currency-form";
import { useSettings } from "@/providers/settings-context";

export default function CurrenciesPage() {
  const { money } = useSettings().settings.sections;
  const state = useSettingsForm("currencies", {
    schema: currenciesSchema,
    toForm: (value): CurrenciesInput => ({
      currencies: value.currencies.map((entry) =>
        currencyEntry(entry, money.value.usdBilling)
      ),
      ratesAsOf: value.ratesAsOf ?? "",
    }),
    toValue: (values) => values,
  });
  const { form, canEdit } = state;
  const { fields, append, remove } = useFieldArray({
    control: form.control,
    name: "currencies",
  });
  const { errors } = form.formState;

  return (
    <>
      <PageHeader
        title="Currencies"
        description="The currencies you work in, and what each is worth in Kenyan shillings"
      />
      <SettingsForm state={state}>
        <Card
          title="Your currencies"
          description="Nothing new can use a currency that is off. Documents and payments that already do keep working, and stay in reports."
        >
          <ul className="flex flex-col divide-y divide-line">
            {fields.map((field, index) => (
              <CurrencyRow
                key={field.id}
                form={form}
                index={index}
                code={field.code}
                dollarRate={plainDecimal(money.value.kesPerUsd)}
                onRemove={canEdit ? () => remove(index) : undefined}
              />
            ))}
          </ul>
          {errors.currencies?.message && (
            <p role="alert" className="mt-2 text-xs text-bad">
              {errors.currencies.message}
            </p>
          )}
          {canEdit && (
            <AddCurrency
              used={fields.map(({ code }) => code)}
              onAdd={(code) =>
                append(
                  currencyEntry(
                    { code, enabled: true, kesRate: null, billing: null },
                    money.value.usdBilling
                  ),
                  { focusName: `currencies.${fields.length}.kesRate` }
                )
              }
            />
          )}
        </Card>
        <Card title="Rates">
          <FieldGrid>
            <FormField
              form={form}
              name="ratesAsOf"
              label="Checked on"
              hint="The day you last checked the rates above"
            >
              {(control) => <Input {...control} type="date" />}
            </FormField>
          </FieldGrid>
        </Card>
      </SettingsForm>
    </>
  );
}
