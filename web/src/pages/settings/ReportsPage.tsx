import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid, Fieldset } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Input } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { plainDecimal } from "@/lib/numbers";
import { mergeAmounts } from "@/lib/settings/changes";
import { reportsSchema } from "@/lib/settings/schemas";
import { PURCHASE_CATEGORIES } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";

export default function ReportsPage() {
  const { settings } = useSettings();
  const codes = settings.sections.currencies.value.currencies.map(
    ({ code }) => code
  );
  const state = useSettingsForm("reports", {
    schema: reportsSchema,
    toForm: (value) => ({
      costOfSalesCategories: [...value.costOfSalesCategories],
      startingCash: Object.fromEntries(
        codes.map((code) => [code, plainDecimal(value.startingCash[code] ?? "")])
      ),
    }),
    toValue: (values, opened) => ({
      // In the order of the list, whatever order they were ticked in.
      costOfSalesCategories: PURCHASE_CATEGORIES.filter((category) =>
        values.costOfSalesCategories.includes(category)
      ),
      startingCash: mergeAmounts(opened.startingCash, values.startingCash, "0"),
    }),
  });
  const { form } = state;

  return (
    <>
      <PageHeader
        title="Reports"
        description="What the income statement and the cashflow need to know"
      />
      <SettingsForm state={state} changedBy="an admin or a manager">
        <Card
          title="Starting cash"
          description="What was in the bank and in cash before the first payment recorded here. It is added to the opening balance of the cashflow. Use a minus for an overdraft."
        >
          <FieldGrid columns={3}>
            {codes.map((code) => (
              <FormField
                key={code}
                form={form}
                name={`startingCash.${code}`}
                label={code}
              >
                {(control) => (
                  <Input {...control} placeholder="0" className="figures" />
                )}
              </FormField>
            ))}
          </FieldGrid>
        </Card>
        <Card
          title="Cost of sales"
          description="Ticked categories are taken off before gross profit. The others are operating expenses."
        >
          <Fieldset legend="Expense categories that count as cost of sales">
            <div className="grid gap-2 sm:grid-cols-2">
              {PURCHASE_CATEGORIES.map((category) => (
                <Checkbox
                  key={category}
                  label={category}
                  value={category}
                  {...form.register("costOfSalesCategories")}
                />
              ))}
            </div>
          </Fieldset>
        </Card>
      </SettingsForm>
    </>
  );
}
