import { BillingFields } from "@/components/settings/BillingFields";
import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { currencyName } from "@/lib/currencies";
import { plainDecimal } from "@/lib/numbers";
import { moneySchema } from "@/lib/settings/schemas";
import type { BillingDefaults, SettingsValue } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";

const billing = (value: BillingDefaults) => ({
  ...value,
  creditLimit: plainDecimal(value.creditLimit),
});

const toForm = (value: SettingsValue<"money">) => ({
  kesPerUsd: plainDecimal(value.kesPerUsd),
  ratesAsOf: value.ratesAsOf ?? "",
  reportingCurrency: value.reportingCurrency,
  usdBilling: billing(value.usdBilling),
  kesBilling: billing(value.kesBilling),
});

export default function MoneyPage() {
  const { settings } = useSettings();
  const state = useSettingsForm("money", {
    schema: moneySchema,
    toForm,
    toValue: (values) => values,
  });
  const { form } = state;
  const enabled = settings.sections.currencies.value.currencies
    .filter((currency) => currency.enabled)
    .map(({ code }) => ({ value: code, label: `${code}, ${currencyName(code)}` }));

  return (
    <>
      <PageHeader
        title="Money and tax"
        description="The dollar rate, the currency of reports, and what new customers start with"
      />
      <SettingsForm state={state} changedBy="an admin or a manager">
        <Card
          title="US dollar rate"
          description="Used to show amounts in the other currency and to work out VAT in shillings. Amounts already saved are never converted."
        >
          <FieldGrid>
            <FormField
              form={form}
              name="kesPerUsd"
              label="Kenyan shillings for one US dollar"
              required
            >
              {(control) => (
                <Input {...control} inputMode="decimal" className="figures" />
              )}
            </FormField>
            <FormField
              form={form}
              name="ratesAsOf"
              label="Checked on"
              hint="Change this when you check or change the rate"
            >
              {(control) => <Input {...control} type="date" />}
            </FormField>
          </FieldGrid>
          <p className="mt-3 text-xs text-muted">
            An invoice or expense can carry its own rate for VAT. Without one,
            this rate is used and the VAT in shillings is marked as estimated.
          </p>
        </Card>
        <Card
          title="Reports"
          description="Statements, reports and the dashboard open in this currency. Anyone can switch while looking."
        >
          <FieldGrid>
            <FormField form={form} name="reportingCurrency" label="Open reports in">
              {(control) => (
                <Select {...control}>
                  <Options options={enabled} />
                </Select>
              )}
            </FormField>
          </FieldGrid>
        </Card>
        <Card
          title="New customers billed in KES"
          description="Customers you already have keep their own terms."
        >
          <BillingFields form={form} name="kesBilling" currency="KES" />
        </Card>
        <Card title="New customers billed in USD">
          <BillingFields form={form} name="usdBilling" currency="USD" />
        </Card>
        <p className="px-1 text-xs text-muted">
          VAT rates are set by law and kept up to date by the app, so they are
          not a setting.
        </p>
      </SettingsForm>
    </>
  );
}
