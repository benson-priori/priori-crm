import type { ReactNode } from "react";

import { SettingsForm } from "@/components/settings/SettingsForm";
import { TaskList } from "@/components/settings/TaskList";
import { FieldGrid, Fieldset } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { plainDecimal } from "@/lib/numbers";
import { mergeAmounts, toFraction, toPercent } from "@/lib/settings/changes";
import { salesDeskSchema, type SalesDeskInput } from "@/lib/settings/schemas";
import { DEAL_STAGES } from "@/lib/settings/values";
import { useOrganisation } from "@/providers/organisation-context";
import { getReps, type Rep } from "@/services/sales-desk";

export default function SalesDeskPage() {
  const reps = useResource("sales-desk/reps", getReps);
  return (
    <>
      <PageHeader
        title="Sales Desk"
        description="The pipeline, quotas and the onboarding checklist"
      />
      <ResourceView resource={reps}>
        {(people) => <SalesDeskForm reps={people} />}
      </ResourceView>
    </>
  );
}

function SalesDeskForm({ reps }: { reps: readonly Rep[] }) {
  const { currencies } = useOrganisation().context;
  const amounts = (stored: Readonly<Record<string, string>> = {}) =>
    Object.fromEntries(
      currencies.map((code) => [code, plainDecimal(stored[code] ?? "")])
    );

  const state = useSettingsForm("sales_desk", {
    schema: salesDeskSchema,
    toForm: (value): SalesDeskInput => ({
      stageProbabilities: Object.fromEntries(
        DEAL_STAGES.map(({ key }) => [
          key,
          toPercent(value.stageProbabilities[key] ?? "0"),
        ])
      ),
      highValue: amounts(value.highValue),
      defaultRepQuota: amounts(value.defaultRepQuota),
      repQuotas: Object.fromEntries(
        reps.map(({ id }) => [id, amounts(value.repQuotas[id])])
      ),
      annualBillingDiscountPct: plainDecimal(value.annualBillingDiscountPct),
      onboardingTasks: value.onboardingTasks.map((label) => ({ label })),
    }),
    toValue: (values, opened) => ({
      stageProbabilities: Object.fromEntries(
        Object.entries(values.stageProbabilities).map(([stage, percent]) => [
          stage,
          toFraction(percent),
        ])
      ),
      highValue: mergeAmounts(opened.highValue, values.highValue),
      defaultRepQuota: mergeAmounts(opened.defaultRepQuota, values.defaultRepQuota),
      // Someone who has left the desk keeps their quota.
      repQuotas: Object.fromEntries(
        Object.entries({
          ...opened.repQuotas,
          ...Object.fromEntries(
            Object.entries(values.repQuotas).map(([id, quotas]) => [
              id,
              mergeAmounts(opened.repQuotas[id] ?? {}, quotas),
            ])
          ),
        }).filter(([, quotas]) => Object.keys(quotas).length > 0)
      ),
      annualBillingDiscountPct: values.annualBillingDiscountPct,
      onboardingTasks: values.onboardingTasks.map(({ label }) => label),
    }),
  });
  const { form, canEdit } = state;

  return (
    <SettingsForm state={state} changedBy="an admin or a manager">
      <Card
        title="Chance of winning"
        description="By stage, in percent. The weighted pipeline is each deal's value times its chance."
      >
        <FieldGrid columns={4}>
          {DEAL_STAGES.map(({ key, label }) => (
            <FormField
              key={key}
              form={form}
              name={`stageProbabilities.${key}`}
              label={`${label} (%)`}
            >
              {(control) => (
                <Input {...control} inputMode="decimal" className="figures" />
              )}
            </FormField>
          ))}
        </FieldGrid>
      </Card>
      <Card
        title="Deals and prices"
        description="A deal of at least the high value is marked in the pipeline. Leave a currency empty for none."
      >
        <FieldGrid columns={3}>
          {currencies.map((code) => (
            <FormField
              key={code}
              form={form}
              name={`highValue.${code}`}
              label={`High value from (${code})`}
            >
              {(control) => (
                <Input {...control} inputMode="decimal" className="figures" />
              )}
            </FormField>
          ))}
          <FormField
            form={form}
            name="annualBillingDiscountPct"
            label="Discount when billed yearly (%)"
            hint="Off the monthly price, on new quotes"
          >
            {(control) => (
              <Input {...control} inputMode="decimal" className="figures" />
            )}
          </FormField>
        </FieldGrid>
      </Card>
      <Card
        title="Yearly quotas"
        description="What each person should win in a year. The dashboard measures a quarter against a quarter of it."
      >
        <div className="flex flex-col gap-5">
          <Quotas
            legend="Everyone without a quota of their own"
            currencies={currencies}
            field={(code) => (
              <FormField
                key={code}
                form={form}
                name={`defaultRepQuota.${code}`}
                label={code}
              >
                {(control) => (
                  <Input
                    {...control}
                    inputMode="decimal"
                    placeholder="No quota"
                    className="figures"
                  />
                )}
              </FormField>
            )}
          />
          {reps.map(({ id, name }) => (
            <Quotas
              key={id}
              legend={name}
              currencies={currencies}
              field={(code) => (
                <FormField
                  key={code}
                  form={form}
                  name={`repQuotas.${id}.${code}`}
                  label={code}
                >
                  {(control) => (
                    <Input
                      {...control}
                      inputMode="decimal"
                      placeholder="As everyone"
                      className="figures"
                    />
                  )}
                </FormField>
              )}
            />
          ))}
        </div>
      </Card>
      <Card
        title="Onboarding checklist"
        description="What each new onboarding starts with, in order. Ones already started keep their tasks."
      >
        <TaskList form={form} canEdit={canEdit} />
      </Card>
    </SettingsForm>
  );
}

function Quotas({
  legend,
  currencies,
  field,
}: {
  legend: string;
  currencies: readonly string[];
  field: (code: string) => ReactNode;
}) {
  return (
    <Fieldset legend={legend}>
      <FieldGrid columns={4}>{currencies.map(field)}</FieldGrid>
    </Fieldset>
  );
}
