import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { TotalsBlock } from "@/components/documents/TotalsBlock";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { errorMessage } from "@/lib/errors";
import { camelPath, submitWith } from "@/lib/forms";
import { plainDecimal } from "@/lib/numbers";
import { linesToBill } from "@/lib/purchase-orders/quantities";
import { orNull } from "@/lib/settings/changes";
import { PURCHASE_CATEGORIES } from "@/lib/settings/values";
import { CATEGORY_OPTIONS } from "@/lib/vendors/form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { calculateTotals } from "@/services/documents";
import type { Expense } from "@/services/expenses";
import {
  billPurchaseOrder,
  type PurchaseOrder,
} from "@/services/purchase-orders";

const schema = (today: string) =>
  z
    .object({
      billDate: z
        .string()
        .min(1, "Enter the date.")
        .refine((date) => date <= today, "The date cannot be in the future."),
      dueDate: z.string().transform(orNull),
      vendorReference: z
        .string()
        .max(100, "Use at most 100 characters.")
        .transform(orNull),
      category: z
        .union([z.enum(PURCHASE_CATEGORIES), z.literal("")])
        .transform((category) => category || null),
    })
    .refine(({ billDate, dueDate }) => !dueDate || dueDate >= billDate, {
      path: ["dueDate"],
      message: "The due date cannot be before the bill date.",
    });

/** Makes an expense of what arrived, or of the whole order when nothing did. */
export function BillDialog({
  order,
  onClose,
  onBilled,
}: {
  order: PurchaseOrder;
  onClose: () => void;
  onBilled: (expense: Expense) => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema(context.reportingDate)),
    defaultValues: {
      billDate: context.reportingDate,
      dueDate: "",
      vendorReference: "",
      category: "",
    } as z.input<ReturnType<typeof schema>>,
  });
  const { errors, isSubmitting } = form.formState;
  const billDate = useWatch({ control: form.control, name: "billDate" });
  const lines = linesToBill(order.line_items ?? []);

  // What the expense will come to, added up by the API as billing does.
  const totals = useResource(
    billDate ? `bill/${order.id}/${order.version}/${billDate}` : null,
    (signal) =>
      calculateTotals(
        "expenses",
        {
          lines: lines.map(({ line, quantity }) => ({
            itemName: line.item_name,
            description: line.description,
            quantity,
            unitPrice: line.unit_price,
            taxType: line.tax_type,
          })),
          query: {
            transactionDate: billDate,
            discount_percentage: order.discount_percentage ?? undefined,
            vatEnabled: order.vat_enabled ?? false,
            vatRate: order.vat_rate ?? undefined,
          },
        },
        signal
      )
  );

  const submit = submitWith(
    form,
    async (bill) => {
      const expense = await billPurchaseOrder(order, bill);
      toast.success(
        `${expense.expense_reference} is made from ${order.po_reference}.`
      );
      onBilled(expense);
    },
    camelPath
  );

  return (
    <Dialog
      title={`Bill ${order.po_reference}`}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Make expense"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <p className="text-sm text-muted">
        This makes an expense you owe {order.vendor.vendor_name}. It is of what
        arrived and is not billed yet, or of the whole order when nothing has
        arrived.
      </p>
      <FieldGrid>
        <FormField form={form} name="billDate" label="Bill date" required>
          {(control) => (
            <Input {...control} type="date" max={context.reportingDate} />
          )}
        </FormField>
        <FormField
          form={form}
          name="dueDate"
          label="Due date"
          hint="Empty follows the vendor’s terms"
        >
          {(control) => <Input {...control} type="date" min={billDate} />}
        </FormField>
        <FormField
          form={form}
          name="vendorReference"
          label="Vendor’s invoice number"
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="category" label="Category">
          {(control) => (
            <Select {...control}>
              <option value="">As for the vendor</option>
              <Options options={CATEGORY_OPTIONS} />
            </Select>
          )}
        </FormField>
      </FieldGrid>
      <div className="rounded-panel border border-line bg-row p-3.5 text-sm">
        <ul className="mb-3 flex flex-col gap-1.5">
          {lines.map(({ line, quantity }) => (
            <li key={line.id} className="flex justify-between gap-4">
              <span className="min-w-0 break-words text-head">
                {line.item_name}
              </span>
              <span className="figures shrink-0 text-muted">
                {plainDecimal(quantity)} of {plainDecimal(line.quantity)}
              </span>
            </li>
          ))}
        </ul>
        <div aria-live="polite" className="border-t border-line pt-3">
          {totals.error ? (
            <p className="text-bad">{errorMessage(totals.error)}</p>
          ) : totals.data ? (
            <TotalsBlock currency={order.currency} totals={totals.data} />
          ) : (
            <p className="text-muted">Adding it up…</p>
          )}
        </div>
      </div>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
