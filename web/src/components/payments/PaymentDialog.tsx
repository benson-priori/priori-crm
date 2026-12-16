import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import { Picker } from "@/components/ui/Combobox";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field, FieldGrid } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { camelPath, submitWith } from "@/lib/forms";
import { formatMoney } from "@/lib/formats";
import {
  PAYMENT_METHODS,
  paymentSchema,
  type PaymentForm,
} from "@/lib/invoices/payments";
import { isNegative, parseDecimal, subtractAmounts } from "@/lib/numbers";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  recordPayment,
  searchPayable,
  type PayableInvoice,
} from "@/services/invoices";

/** Only what is still owed: an invoice in credit has nothing to fill in. */
const owed = (invoice: PayableInvoice | undefined) =>
  invoice && Number(invoice.balance) > 0 ? invoice.balance : "";

/** Records money that came in for an invoice. It may be more than is owed. */
export function PaymentDialog({
  invoice: fixed,
  customerId,
  onClose,
  onSaved,
}: {
  /** The invoice it is for. Without one it is chosen here. */
  invoice?: PayableInvoice | undefined;
  /** Offer only this customer's invoices. */
  customerId?: string | undefined;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const [invoice, setInvoice] = useState(fixed);
  const form = useForm({
    resolver: zodResolver(paymentSchema(invoice?.date, context.reportingDate)),
    defaultValues: {
      invoiceId: fixed?.id ?? "",
      amount: owed(fixed),
      paymentDate: context.reportingDate,
      paymentMethod: "bank_transfer",
      reference: "",
      notes: "",
    } satisfies PaymentForm as PaymentForm,
  });
  const { errors, isSubmitting, isSubmitted } = form.formState;
  const [typed, method] = useWatch({
    control: form.control,
    name: ["amount", "paymentMethod"],
  });
  const amount = parseDecimal(typed);
  const left =
    invoice && amount && /^\d+(\.\d{1,2})?$/.test(amount)
      ? subtractAmounts(invoice.balance, amount)
      : undefined;

  const choose = (next: PayableInvoice) => {
    setInvoice(next);
    form.setValue("invoiceId", next.id, { shouldValidate: isSubmitted });
    form.setValue("amount", owed(next));
  };

  const submit = submitWith(
    form,
    async ({ invoiceId, ...payment }) => {
      await recordPayment(invoiceId, payment);
      toast.success(
        `The payment of ${formatMoney(payment.amount, invoice?.currency ?? "")} is recorded.`
      );
      onSaved();
    },
    camelPath
  );

  return (
    <Dialog
      title={fixed ? `Record a payment for ${fixed.label}` : "Record a payment"}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Record payment"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      {!fixed && (
        <Field
          label="Invoice"
          required
          error={errors.invoiceId?.message}
          hint={
            invoice && (
              <>
                <Money amount={invoice.balance} currency={invoice.currency} />{" "}
                to pay
              </>
            )
          }
        >
          {(control) => (
            <Picker
              control={{
                ...control,
                placeholder: "Search by number or customer",
              }}
              selected={invoice}
              source={`payable/${customerId ?? ""}`}
              load={(search, signal) =>
                searchPayable(search, signal, customerId)
              }
              none="No issued invoice matches."
              onSelect={choose}
            />
          )}
        </Field>
      )}
      <FieldGrid>
        <FormField
          form={form}
          name="amount"
          label={invoice ? `Amount (${invoice.currency})` : "Amount"}
          required
        >
          {(control) => (
            <Input {...control} inputMode="decimal" className="figures" />
          )}
        </FormField>
        <FormField form={form} name="paymentDate" label="Received on" required>
          {(control) => (
            <Input
              {...control}
              type="date"
              min={invoice?.date}
              max={context.reportingDate}
            />
          )}
        </FormField>
        <FormField form={form} name="paymentMethod" label="Method" required>
          {(control) => (
            <Select {...control}>
              <Options options={PAYMENT_METHODS} />
            </Select>
          )}
        </FormField>
        <FormField
          form={form}
          name="reference"
          label="Reference"
          required={method !== "cash"}
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
      </FieldGrid>
      <FormField
        form={form}
        name="notes"
        label="Note"
        hint="Only for your team"
      >
        {(control) => <Textarea {...control} rows={2} />}
      </FormField>
      {invoice && left !== undefined && (
        <p
          role="status"
          className="rounded-button bg-neutral-bg px-3 py-2.5 text-sm text-head"
        >
          {isNegative(left) ? (
            <>
              This is more than is owed.{" "}
              <Money
                amount={subtractAmounts("0", left)}
                currency={invoice.currency}
              />{" "}
              becomes the customer&apos;s credit.
            </>
          ) : (
            <>
              Left to pay after this:{" "}
              <Money amount={left} currency={invoice.currency} />
            </>
          )}
        </p>
      )}
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
