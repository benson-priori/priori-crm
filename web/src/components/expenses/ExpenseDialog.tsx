import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import { LiveTotals } from "@/components/documents/LiveTotals";
import { TotalsBlock } from "@/components/documents/TotalsBlock";
import { FilesField } from "@/components/expenses/FilesField";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import {
  Checkbox,
  Input,
  Options,
  Select,
  Textarea,
} from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { useTotals } from "@/hooks/useTotals";
import { useVendorField } from "@/hooks/useVendorField";
import { startingTax, taxOptions } from "@/lib/documents/tax";
import { errorMessage } from "@/lib/errors";
import {
  expenseBody,
  expenseChanges,
  expenseField,
  expenseLine,
  expenseSchema,
  expenseToForm,
  isOneAmount,
  newExpense,
} from "@/lib/expenses/form";
import { addDays } from "@/lib/formats";
import { submitWith } from "@/lib/forms";
import { decimal, plainDecimal } from "@/lib/numbers";
import { PAYMENT_METHODS } from "@/lib/payments";
import { CATEGORY_OPTIONS, toCategory } from "@/lib/vendors/form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { attachFile } from "@/services/attachments";
import {
  createExpense,
  EXPENSE_FILE_MEGABYTES,
  updateExpense,
  type Expense,
} from "@/services/expenses";
import type { Vendor } from "@/services/vendors";

/** Adds an expense, or changes one. */
export function ExpenseDialog({
  expense,
  vendor: opened,
  onClose,
  onSaved,
}: {
  /** The one being changed. Left out for a new one. */
  expense?: Expense | undefined;
  /** Who it is from, when that is known already. */
  vendor?: Vendor | undefined;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { context, can } = useOrganisation();
  const toast = useToast();
  const today = context.reportingDate;
  const fixedAmount = Boolean(expense && !isOneAmount(expense));
  const [files, setFiles] = useState<readonly File[]>([]);

  const dueAfter = (vendor: Vendor, date: string) =>
    date &&
    addDays(
      date,
      vendor.payment_terms_days ?? context.documents.expenseDueDays
    );
  /** What a vendor fills in of a new expense. */
  const fromVendor = (vendor: Vendor, date: string) => ({
    partyId: vendor.id,
    category: toCategory(vendor.category),
    taxType: startingTax(vendor.currency),
    dueDate: dueAfter(vendor, date),
  });

  const form = useForm({
    resolver: zodResolver(
      expenseSchema(today, { isNew: !expense, fixedAmount })
    ),
    defaultValues: expense
      ? expenseToForm(expense)
      : {
          ...newExpense({ today, tax: startingTax("KES") }),
          ...(opened && fromVendor(opened, today)),
        },
  });
  const { errors, isSubmitting, isSubmitted, dirtyFields } = form.formState;
  // Until someone sets it, the due date follows the vendor and the date.
  const dueFollows = !expense && !dirtyFields.dueDate;

  const { vendor, field, dialog } = useVendorField({
    opened,
    onChoose: (next) => {
      form.setValue("partyId", next.id, {
        shouldDirty: true,
        shouldValidate: isSubmitted,
      });
      if (expense) return;
      const filled = fromVendor(next, form.getValues("date"));
      form.setValue("category", filled.category);
      form.setValue("taxType", filled.taxType);
      if (dueFollows) form.setValue("dueDate", filled.dueDate);
    },
  });
  const currency = vendor?.currency ?? "KES";
  const settingsRate = context.kesRates[currency];

  const [date, amount, taxType, paid, method] = useWatch({
    control: form.control,
    name: ["date", "amount", "taxType", "paid", "paymentMethod"],
  });
  const typed = decimal({ places: 2, positive: true }).safeParse(amount);
  const live = useTotals(
    "expenses",
    typed.success && !fixedAmount
      ? {
          lines: [expenseLine("", typed.data, taxType)],
          places: [0],
          query: { transactionDate: date || undefined, vatEnabled: false },
        }
      : null
  );

  const submit = submitWith(
    form,
    async (values) => {
      const saved = expense
        ? await updateExpense(expense, expenseChanges(expense, values))
        : await createExpense(expenseBody(values, currency));
      // The expense is saved by now: a file that is refused does not undo it.
      const refused: string[] = [];
      for (const file of files) {
        try {
          await attachFile(`expenses/${saved.id}`, file, "form");
        } catch (error) {
          refused.push(`${file.name}: ${errorMessage(error)}`);
        }
      }
      toast.success(`${saved.expense_reference} is saved.`);
      if (refused.length) {
        toast.error(
          `Not attached. ${refused.join(" ")} You can attach files on the page of the expense.`
        );
      }
      onSaved();
    },
    expenseField
  );

  return (
    <>
      <Dialog
        title={expense ? `Edit ${expense.expense_reference}` : "Add expense"}
        wide
        onClose={onClose}
        busy={isSubmitting}
        onSubmit={(event) => void submit(event)}
        footer={
          <DialogActions
            confirmLabel={expense ? "Save changes" : "Add expense"}
            onCancel={onClose}
            pending={isSubmitting}
          />
        }
      >
        {expense?.purchase_order_id ? (
          <p className="text-sm text-muted">
            This bills {expense.po_reference}, so its vendor and items stay as
            they are. To change those, cancel it and bill the order again.
          </p>
        ) : (
          field(errors.partyId?.message)
        )}
        <FormField
          form={form}
          name="description"
          label="What it was for"
          required
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FieldGrid>
          <FormField form={form} name="category" label="Category" required>
            {(control) => (
              <Select {...control}>
                <Options options={CATEGORY_OPTIONS} />
              </Select>
            )}
          </FormField>
          <FormField
            form={form}
            name="reference"
            label="Vendor’s invoice number"
          >
            {(control) => <Input {...control} autoComplete="off" />}
          </FormField>
          <FormField form={form} name="date" label="Expense date" required>
            {({ onChange, ...control }) => (
              <Input
                {...control}
                type="date"
                max={today}
                onChange={(event) => {
                  void onChange(event);
                  if (vendor && dueFollows)
                    form.setValue(
                      "dueDate",
                      dueAfter(vendor, event.target.value)
                    );
                }}
              />
            )}
          </FormField>
          <FormField
            form={form}
            name="dueDate"
            label="Due date"
            required={Boolean(expense)}
            hint={!expense && "Empty follows the vendor’s terms"}
          >
            {(control) => <Input {...control} type="date" min={date} />}
          </FormField>
          {!fixedAmount && (
            <>
              <FormField
                form={form}
                name="amount"
                label={`Amount before tax (${currency})`}
                required
              >
                {(control) => (
                  <Input {...control} inputMode="decimal" className="figures" />
                )}
              </FormField>
              <FormField form={form} name="taxType" label="Tax" required>
                {(control) => (
                  <Select {...control}>
                    <Options options={taxOptions(date, taxType)} />
                  </Select>
                )}
              </FormField>
            </>
          )}
          {!expense && currency !== "KES" && (
            <FormField
              form={form}
              name="exchangeRate"
              label={`Shillings for 1 ${currency}`}
              hint={
                settingsRate
                  ? `Empty uses ${plainDecimal(settingsRate)} from Settings, as an estimate.`
                  : "For the VAT report. Settings has no rate for it."
              }
            >
              {(control) => (
                <Input {...control} inputMode="decimal" className="figures" />
              )}
            </FormField>
          )}
        </FieldGrid>
        <div className="rounded-panel border border-line bg-row p-3.5">
          {fixedAmount && expense ? (
            <TotalsBlock currency={expense.currency} totals={expense} />
          ) : (
            <LiveTotals
              live={live}
              currency={currency}
              empty="The total shows here once there is an amount."
            />
          )}
        </div>
        <FormField form={form} name="notes" label="Note">
          {(control) => <Textarea {...control} rows={2} />}
        </FormField>
        {!expense && (
          <FilesField
            files={files}
            maxMegabytes={EXPENSE_FILE_MEGABYTES}
            onChange={setFiles}
          />
        )}
        {!expense && can({ role: "manager" }) && (
          <div className="flex flex-col gap-4 border-t border-line pt-4">
            <Checkbox
              {...form.register("paid")}
              label="Already paid"
              hint="Records a payment of the whole amount on the expense date."
            />
            {paid && (
              <FieldGrid>
                <FormField
                  form={form}
                  name="paymentMethod"
                  label="Method"
                  required
                >
                  {(control) => (
                    <Select {...control}>
                      <Options options={PAYMENT_METHODS} />
                    </Select>
                  )}
                </FormField>
                <FormField
                  form={form}
                  name="paymentReference"
                  label="Payment reference"
                  required={method !== "cash"}
                >
                  {(control) => <Input {...control} autoComplete="off" />}
                </FormField>
              </FieldGrid>
            )}
          </div>
        )}
        <FormError message={errors.root?.message} />
      </Dialog>
      {dialog}
    </>
  );
}
