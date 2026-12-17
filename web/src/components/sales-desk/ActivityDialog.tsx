import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";

import { FollowUpFields } from "@/components/sales-desk/FollowUpFields";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { camelPath, submitWith } from "@/lib/forms";
import { LOGGED_TYPES } from "@/lib/sales-desk/activities";
import {
  activitySchema,
  newActivity,
  toActivity,
} from "@/lib/sales-desk/deal-form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { logActivity, type Deal, type DealRow } from "@/services/deals";

/** Logs what happened on a deal, and plans what comes next. */
export function ActivityDialog({
  deal,
  completing = false,
  onClose,
  onSaved,
}: {
  deal: DealRow;
  /** The planned follow-up is what happened. */
  completing?: boolean;
  onClose: () => void;
  onSaved: (deal: Deal) => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(activitySchema),
    defaultValues: newActivity(
      context.reportingDate,
      completing ? deal.follow_up : null
    ),
  });
  const next = useWatch({ control: form.control, name: "next" });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await logActivity(deal.id, toActivity(values));
      toast.success("The activity is logged.");
      onSaved(saved);
    },
    camelPath
  );
  // Only an open deal has something planned.
  const open = deal.status === "open";

  return (
    <Dialog
      title={completing ? "Complete the follow-up" : "Log activity"}
      wide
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
      <FieldGrid>
        <FormField form={form} name="type" label="Type">
          {(control) => (
            <Select {...control}>
              <Options options={LOGGED_TYPES} />
            </Select>
          )}
        </FormField>
        <FormField form={form} name="activityDate" label="Date" required>
          {(control) => (
            <Input {...control} type="date" max={context.reportingDate} />
          )}
        </FormField>
      </FieldGrid>
      <FormField form={form} name="note" label="What happened" required>
        {(control) => <Textarea {...control} />}
      </FormField>
      {open && (
        <FormField form={form} name="next" label="Next follow-up">
          {(control) => (
            <Select {...control}>
              {!completing && (
                <option value="keep">
                  {deal.follow_up ? "Keep the one planned" : "Plan it later"}
                </option>
              )}
              <option value="plan">Plan a new one</option>
              {(completing || deal.follow_up) && (
                <option value="none">None</option>
              )}
            </Select>
          )}
        </FormField>
      )}
      {next === "plan" && (
        <FollowUpFields
          register={(name) => form.register(`followUp.${name}`)}
          errors={errors.followUp}
          required
        />
      )}
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
