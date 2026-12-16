import { useWatch } from "react-hook-form";

import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Input, Options, Select } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { currencyName } from "@/lib/currencies";
import { withCurrent } from "@/lib/settings/options";
import { paymentsSchema } from "@/lib/settings/schemas";
import type { SettingsValue } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";

const toForm = ({ bank, mpesa }: SettingsValue<"payments">) => ({
  bank: {
    on: bank !== null,
    accountName: bank?.accountName ?? "",
    accountNumber: bank?.accountNumber ?? "",
    currency: bank?.currency ?? "KES",
    bankName: bank?.bankName ?? "",
    branch: bank?.branch ?? "",
    swiftCode: bank?.swiftCode ?? "",
  },
  mpesa: {
    on: mpesa !== null,
    paybill: mpesa?.paybill ?? "",
    account: mpesa?.account ?? "",
    name: mpesa?.name ?? "",
  },
});

export default function PaymentsPage() {
  const { payments, currencies } = useSettings().settings.sections;
  const state = useSettingsForm("payments", {
    schema: paymentsSchema,
    toForm,
    toValue: (values) => values,
  });
  const { form } = state;
  const [bankOn, mpesaOn] = useWatch({
    control: form.control,
    name: ["bank.on", "mpesa.on"],
  });
  const codes = currencies.value.currencies.map(({ code }) => ({
    value: code,
    label: `${code}, ${currencyName(code)}`,
  }));

  return (
    <>
      <PageHeader
        title="Payment details"
        description="How customers pay you. Printed on invoices and statements."
      />
      <SettingsForm state={state}>
        <p className="rounded-button bg-warn-bg px-3 py-2.5 text-sm text-warn">
          Invoices you have already issued keep the payment details they were
          issued with. A change here counts for invoices issued from now on.
        </p>
        <Card title="Bank account">
          <div className="flex flex-col gap-4">
            <Checkbox
              label="Customers can pay into a bank account"
              {...form.register("bank.on")}
            />
            {bankOn && (
              <FieldGrid>
                <FormField form={form} name="bank.accountName" label="Account name" required>
                  {(control) => <Input {...control} autoComplete="off" />}
                </FormField>
                <FormField form={form} name="bank.accountNumber" label="Account number or IBAN" required>
                  {(control) => (
                    <Input {...control} autoComplete="off" className="figures" />
                  )}
                </FormField>
                <FormField form={form} name="bank.bankName" label="Bank" required>
                  {(control) => <Input {...control} autoComplete="off" />}
                </FormField>
                <FormField form={form} name="bank.branch" label="Branch">
                  {(control) => <Input {...control} autoComplete="off" />}
                </FormField>
                <FormField form={form} name="bank.currency" label="Currency of the account">
                  {(control) => (
                    <Select {...control}>
                      <Options
                        options={withCurrent(
                          codes,
                          payments.value.bank?.currency ?? null
                        )}
                      />
                    </Select>
                  )}
                </FormField>
                <FormField
                  form={form}
                  name="bank.swiftCode"
                  label="SWIFT code"
                  hint="For payments from abroad"
                >
                  {(control) => (
                    <Input {...control} autoComplete="off" autoCapitalize="characters" />
                  )}
                </FormField>
              </FieldGrid>
            )}
          </div>
        </Card>
        <Card title="M-Pesa">
          <div className="flex flex-col gap-4">
            <Checkbox
              label="Customers can pay by M-Pesa paybill"
              {...form.register("mpesa.on")}
            />
            {mpesaOn && (
              <FieldGrid columns={3}>
                <FormField form={form} name="mpesa.paybill" label="Paybill number" required>
                  {(control) => (
                    <Input {...control} inputMode="numeric" autoComplete="off" className="figures" />
                  )}
                </FormField>
                <FormField form={form} name="mpesa.account" label="Account number" required>
                  {(control) => (
                    <Input {...control} autoComplete="off" className="figures" />
                  )}
                </FormField>
                <FormField form={form} name="mpesa.name" label="Name shown on M-Pesa">
                  {(control) => <Input {...control} autoComplete="off" />}
                </FormField>
              </FieldGrid>
            )}
          </div>
        </Card>
      </SettingsForm>
    </>
  );
}
