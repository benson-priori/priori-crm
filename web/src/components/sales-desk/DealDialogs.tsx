/** The small forms of a deal: its next follow-up, losing it and parking it. */
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { FollowUpFields } from "@/components/sales-desk/FollowUpFields";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { addDays } from "@/lib/formats";
import { camelPath, submitWith } from "@/lib/forms";
import {
  followUpSchema,
  lostSchema,
  parkSchema,
} from "@/lib/sales-desk/deal-form";
import { LOST_REASONS } from "@/lib/sales-desk/deals";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  closeDeal,
  parkDeal,
  planFollowUp,
  type Deal,
  type DealRow,
} from "@/services/deals";

interface Props {
  deal: DealRow;
  onClose: () => void;
  onSaved: (deal: Deal) => void;
}

export function FollowUpDialog({ deal, onClose, onSaved }: Props) {
  const { context } = useOrganisation();
  const toast = useToast();
  const { follow_up: planned } = deal;
  const form = useForm({
    resolver: zodResolver(followUpSchema),
    defaultValues: {
      date: planned?.date ?? addDays(context.reportingDate, 2),
      type: planned?.type ?? "call",
      note: planned?.note ?? "",
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await planFollowUp(deal.id, values);
      toast.success("The follow-up is planned.");
      onSaved(saved);
    },
    camelPath
  );
  return (
    <Dialog
      title={planned ? "Change the follow-up" : "Plan a follow-up"}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Save"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FollowUpFields register={form.register} errors={errors} required />
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}

export function LostDialog({ deal, onClose, onSaved }: Props) {
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(lostSchema),
    // Nothing is chosen at first, so nobody saves a reason by accident.
    defaultValues: { reason: "" as (typeof LOST_REASONS)[number], note: "" },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await closeDeal(deal.id, { result: "lost", ...values });
      toast.success(`${deal.name} is marked as lost.`);
      onSaved(saved);
    },
    camelPath
  );
  return (
    <Dialog
      title={`Mark ${deal.name} as lost?`}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Mark as lost"
          variant="danger"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FormField form={form} name="reason" label="Reason" required>
        {(control) => (
          <Select {...control}>
            <option value="">Choose a reason</option>
            <Options
              options={LOST_REASONS.map((value) => ({ value, label: value }))}
            />
          </Select>
        )}
      </FormField>
      <FormField form={form} name="note" label="Note">
        {(control) => <Textarea {...control} rows={2} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}

export function ParkDialog({ deal, onClose, onSaved }: Props) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(parkSchema),
    defaultValues: {
      parkedUntil: addDays(context.reportingDate, 90),
      note: "",
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await parkDeal(deal.id, values);
      toast.success(`${deal.name} is in the future pipeline.`);
      onSaved(saved);
    },
    camelPath
  );
  return (
    <Dialog
      title="Move to the future pipeline"
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Move"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <p className="text-sm text-muted">
        {deal.name} leaves the pipeline and its totals until you bring it back.
      </p>
      <FormField
        form={form}
        name="parkedUntil"
        label="Take it up again on"
        required
      >
        {(control) => (
          <Input
            {...control}
            type="date"
            min={addDays(context.reportingDate, 1)}
          />
        )}
      </FormField>
      <FormField form={form} name="note" label="Why it waits" required>
        {(control) => <Textarea {...control} rows={2} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
