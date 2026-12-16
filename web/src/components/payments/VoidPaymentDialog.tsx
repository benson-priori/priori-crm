import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import { formatMoney } from "@/lib/formats";
import { useToast } from "@/providers/feedback-context";
import { voidPayment } from "@/services/invoices";

const schema = z.object({
  reason: z
    .string()
    .trim()
    .min(1, "Say why, so others understand it later.")
    .max(500, "Use at most 500 characters."),
});

/** Takes back a payment that was recorded by mistake, with a reason. */
export function VoidPaymentDialog({
  payment,
  onClose,
  onVoided,
}: {
  payment: {
    id: string;
    invoiceId: string;
    amount: string;
    currency: string;
  };
  onClose: () => void;
  onVoided: () => void;
}) {
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { reason: "" },
  });
  const { errors, isSubmitting } = form.formState;
  const amount = formatMoney(payment.amount, payment.currency);
  const submit = submitWith(form, async ({ reason }) => {
    await voidPayment(payment.invoiceId, payment.id, reason);
    toast.success(`The payment of ${amount} is voided.`);
    onVoided();
  });
  return (
    <Dialog
      title={`Void the payment of ${amount}?`}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Void payment"
          variant="danger"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <p>
        Do this for a payment that was recorded by mistake. The invoice owes the
        amount again, and the payment no longer counts in any balance, statement
        or report. It stays in the history, and this cannot be undone.
      </p>
      <FormField form={form} name="reason" label="What was wrong?" required>
        {(control) => <Textarea {...control} rows={2} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
