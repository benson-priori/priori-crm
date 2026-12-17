import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { camelPath, submitWith } from "@/lib/forms";
import { plainDecimal } from "@/lib/numbers";
import { linesToReceive, toReceive } from "@/lib/purchase-orders/quantities";
import { receiptSchema } from "@/lib/purchase-orders/receipt";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  receivePurchaseOrder,
  type PurchaseOrder,
} from "@/services/purchase-orders";

/** Records a delivery: how much of each item arrived, and when. */
export function ReceiveDialog({
  order,
  onClose,
  onSaved,
}: {
  order: PurchaseOrder;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const lines = linesToReceive(order.line_items ?? []);
  const form = useForm({
    resolver: zodResolver(
      receiptSchema(order.order_date, context.reportingDate)
    ),
    defaultValues: {
      receivedOn: context.reportingDate,
      lines: lines.map((line) => ({
        lineId: line.id,
        left: toReceive(line),
        quantity: plainDecimal(toReceive(line)),
      })),
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (receipt) => {
      await receivePurchaseOrder(order, receipt);
      toast.success(`The delivery for ${order.po_reference} is recorded.`);
      onSaved();
    },
    camelPath
  );
  return (
    <Dialog
      title={`Receive ${order.po_reference}`}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Record delivery"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FormField form={form} name="receivedOn" label="Received on" required>
        {(control) => (
          <Input
            {...control}
            type="date"
            min={order.order_date}
            max={context.reportingDate}
          />
        )}
      </FormField>
      <ul className="flex flex-col divide-y divide-line rounded-panel border border-line">
        {lines.map((line, place) => (
          <li key={line.id} className="px-3.5 py-3">
            <FormField
              form={form}
              name={`lines.${place}.quantity`}
              label={line.item_name}
              hint={`${plainDecimal(toReceive(line))} of ${plainDecimal(line.quantity)} still to arrive`}
            >
              {(control) => (
                <Input
                  {...control}
                  inputMode="decimal"
                  className="figures max-w-40"
                />
              )}
            </FormField>
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted">
        Put 0 for an item that did not arrive. You can receive the rest later.
      </p>
      <FormError
        message={
          errors.lines?.root?.message ??
          errors.lines?.message ??
          errors.root?.message
        }
      />
    </Dialog>
  );
}
