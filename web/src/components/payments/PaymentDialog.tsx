import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import type { PaymentSide } from "@/components/payments/sides";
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
} from "@/lib/payments";
import { isNegative, parseDecimal, subtractAmounts } from "@/lib/numbers";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import type { Payable } from "@/services/payments";

/** Only what is still owed: one in credit has nothing to fill in. */
const owed = (document: Payable | undefined) =>
  document && Number(document.balance) > 0 ? document.balance : "";

/** Records a payment on an invoice or an expense. It may be more than is owed. */
export function PaymentDialog({
  side,
  document: fixed,
  partyId,
  onClose,
  onSaved,
}: {
  side: PaymentSide;
  /** What it is for. Without one it is chosen here. */
  document?: Payable | undefined;
  /** Offer only those of this customer or vendor. */
  partyId?: string | undefined;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const [document, setDocument] = useState(fixed);
  const form = useForm({
    resolver: zodResolver(
      paymentSchema(side.noun, document?.date, context.reportingDate)
    ),
    defaultValues: {
      documentId: fixed?.id ?? "",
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
    document && amount && /^\d+(\.\d{1,2})?$/.test(amount)
      ? subtractAmounts(document.balance, amount)
      : undefined;

  const choose = (next: Payable) => {
    setDocument(next);
    form.setValue("documentId", next.id, { shouldValidate: isSubmitted });
    form.setValue("amount", owed(next));
  };

  const submit = submitWith(
    form,
    async ({ documentId, ...payment }) => {
      await side.record(documentId, payment);
      toast.success(
        `The payment of ${formatMoney(payment.amount, document?.currency ?? "")} is recorded.`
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
          label={side.label}
          required
          error={errors.documentId?.message}
          hint={
            document && (
              <>
                <Money amount={document.balance} currency={document.currency} />{" "}
                to pay
              </>
            )
          }
        >
          {(control) => (
            <Picker
              control={{
                ...control,
                placeholder: side.placeholder,
              }}
              selected={document}
              source={`payable/${side.noun}/${partyId ?? ""}`}
              load={(search, signal) => side.search(search, signal, partyId)}
              none={side.none}
              onSelect={choose}
            />
          )}
        </Field>
      )}
      <FieldGrid>
        <FormField
          form={form}
          name="amount"
          label={document ? `Amount (${document.currency})` : "Amount"}
          required
        >
          {(control) => (
            <Input {...control} inputMode="decimal" className="figures" />
          )}
        </FormField>
        <FormField form={form} name="paymentDate" label={side.date} required>
          {(control) => (
            <Input
              {...control}
              type="date"
              min={document?.date}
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
      {document && left !== undefined && (
        <p
          role="status"
          className="rounded-button bg-neutral-bg px-3 py-2.5 text-sm text-head"
        >
          {isNegative(left) ? (
            <>
              This is more than is owed.{" "}
              <Money
                amount={subtractAmounts("0", left)}
                currency={document.currency}
              />{" "}
              {side.credit}
            </>
          ) : (
            <>
              Left to pay after this:{" "}
              <Money amount={left} currency={document.currency} />
            </>
          )}
        </p>
      )}
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
