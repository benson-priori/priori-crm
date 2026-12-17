import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { countries } from "@/lib/countries";
import { documentsSchema } from "@/lib/settings/schemas";
import type { SettingsValue } from "@/lib/settings/values";

const COUNTRIES = countries();

const PREFIXES = [
  { name: "invoicePrefix", label: "Invoices" },
  { name: "quotePrefix", label: "Quotes" },
  { name: "expensePrefix", label: "Expenses" },
  { name: "purchaseOrderPrefix", label: "Purchase orders" },
] as const;

const DAYS = [
  { name: "invoiceDueDays", label: "Invoices are due after (days)" },
  { name: "quoteValidDays", label: "Quotes are valid for (days)" },
  { name: "expenseDueDays", label: "Expenses are due after (days)" },
] as const;

const TERMS = [
  { name: "invoiceTerms", label: "On invoices" },
  { name: "quoteTerms", label: "On quotes" },
  { name: "purchaseOrderTerms", label: "On purchase orders" },
] as const;

const MESSAGES = [
  { name: "invoiceMessage", label: "With an invoice" },
  { name: "quoteMessage", label: "With a quote" },
  { name: "purchaseOrderMessage", label: "With a purchase order" },
] as const;

const toForm = (value: SettingsValue<"documents">) => ({
  ...value,
  invoiceDueDays: String(value.invoiceDueDays),
  quoteValidDays: String(value.quoteValidDays),
  expenseDueDays: String(value.expenseDueDays),
  invoiceTerms: value.invoiceTerms ?? "",
  quoteTerms: value.quoteTerms ?? "",
  purchaseOrderTerms: value.purchaseOrderTerms ?? "",
  invoiceMessage: value.invoiceMessage ?? "",
  quoteMessage: value.quoteMessage ?? "",
  purchaseOrderMessage: value.purchaseOrderMessage ?? "",
});

export default function DocumentsPage() {
  const state = useSettingsForm("documents", {
    schema: documentsSchema,
    toForm,
    toValue: (values) => values,
  });
  const { form } = state;

  return (
    <>
      <PageHeader
        title="Numbering and terms"
        description="What new documents start with. Documents you already have do not change."
      />
      <SettingsForm state={state} changedBy="an admin or a manager">
        <Card
          title="Numbers"
          description="The letters in front of each number, as in INV-0001. Counting goes on when you change them, so no number is used twice."
        >
          <FieldGrid columns={4}>
            {PREFIXES.map(({ name, label }) => (
              <FormField key={name} form={form} name={name} label={label}>
                {(control) => (
                  <Input
                    {...control}
                    autoCapitalize="characters"
                    className="uppercase"
                  />
                )}
              </FormField>
            ))}
          </FieldGrid>
        </Card>
        <Card
          title="Due dates"
          description="Anyone making a document can change its date."
        >
          <FieldGrid columns={3}>
            {DAYS.map(({ name, label }) => (
              <FormField key={name} form={form} name={name} label={label}>
                {(control) => (
                  <Input {...control} inputMode="numeric" className="figures" />
                )}
              </FormField>
            ))}
          </FieldGrid>
        </Card>
        <Card
          title="Notes and terms"
          description="Printed at the end of new documents."
        >
          <div className="flex flex-col gap-4">
            {TERMS.map(({ name, label }) => (
              <FormField key={name} form={form} name={name} label={label}>
                {(control) => <Textarea {...control} />}
              </FormField>
            ))}
          </div>
        </Card>
        <Card
          title="Email text"
          description="Takes the place of the closing line of the email. The greeting, number, amount and your name stay."
        >
          <div className="flex flex-col gap-4">
            {MESSAGES.map(({ name, label }) => (
              <FormField key={name} form={form} name={name} label={label}>
                {(control) => <Textarea {...control} />}
              </FormField>
            ))}
          </div>
        </Card>
        <Card title="Tax number">
          <FieldGrid>
            <FormField
              form={form}
              name="jurisdiction"
              label="Country"
              hint="Decides what your tax number is called on documents, such as KRA PIN in Kenya"
            >
              {(control) => (
                <Select {...control}>
                  <Options options={COUNTRIES} />
                </Select>
              )}
            </FormField>
          </FieldGrid>
        </Card>
      </SettingsForm>
    </>
  );
}
