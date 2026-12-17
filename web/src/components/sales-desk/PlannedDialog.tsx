import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { WithReps, type Reps } from "@/components/sales-desk/WithReps";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { useCompanyField } from "@/hooks/useCompanyField";
import { camelPath, submitWith } from "@/lib/forms";
import { withOwner } from "@/lib/sales-desk/people";
import {
  newPlanned,
  PLANNED_TYPES,
  plannedSchema,
  plannedToForm,
} from "@/lib/sales-desk/planned-form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import type { Company } from "@/services/companies";
import { createPlanned, updatePlanned, type Planned } from "@/services/future";

interface Props {
  /** The one to change. A new one when left out. */
  planned?: Planned | undefined;
  company?: Company | undefined;
  onClose: () => void;
  onSaved: () => void;
}

/** Plans something to sell later, or changes it. */
export function PlannedDialog(props: Props) {
  return (
    <WithReps title="Planned deal" onClose={props.onClose}>
      {(reps) => <PlannedForm {...props} reps={reps} />}
    </WithReps>
  );
}

function PlannedForm({
  planned,
  company,
  onClose,
  onSaved,
  reps,
}: Props & { reps: Reps }) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(plannedSchema),
    defaultValues: planned
      ? plannedToForm(planned)
      : newPlanned(context.reportingDate, {
          companyId: company?.id ?? "",
          ownerId: company?.owner?.id ?? reps.mine,
        }),
  });
  const { errors, isSubmitting } = form.formState;
  const [currency, setCurrency] = useState(
    planned?.currency ?? company?.currency
  );
  /** What it shares with the parked deal it holds. */
  const locked = planned?.deal
    ? `Fixed by ${planned.deal.deal_number}, which waits here.`
    : undefined;
  const at = planned?.company ?? company;
  const companyField = useCompanyField({
    opened: at && { id: at.id, label: at.name },
    locked,
    onChoose: (chosen) => {
      form.setValue("companyId", chosen.id, { shouldValidate: true });
      setCurrency(chosen.currency);
      if (!planned && chosen.owner) form.setValue("ownerId", chosen.owner.id);
    },
  });
  const submit = submitWith(
    form,
    async (values) => {
      await (planned ? updatePlanned(planned, values) : createPlanned(values));
      toast.success(
        planned
          ? "Your changes are saved."
          : `${values.title} is in the future pipeline.`
      );
      onSaved();
    },
    camelPath
  );

  return (
    <>
      <Dialog
        title={planned ? "Edit planned deal" : "Plan a deal"}
        wide
        onClose={onClose}
        busy={isSubmitting}
        onSubmit={(event) => void submit(event)}
        footer={
          <DialogActions
            confirmLabel={planned ? "Save changes" : "Add"}
            onCancel={onClose}
            pending={isSubmitting}
          />
        }
      >
        {companyField.field(errors.companyId?.message)}
        <FormField
          form={form}
          name="title"
          label="What you would sell"
          required
        >
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FieldGrid>
          <FormField form={form} name="engageOn" label="Take it up on" required>
            {(control) => <Input {...control} type="date" />}
          </FormField>
          <FormField
            form={form}
            name="estValue"
            label={`Value a year${currency ? ` (${currency})` : ""}`}
          >
            {(control) => (
              <Input
                {...control}
                inputMode="decimal"
                placeholder="0.00"
                className="figures"
              />
            )}
          </FormField>
          <FormField
            form={form}
            name="type"
            label="Type"
            hint={
              locked ? undefined : "Parked: you spoke already. Nurture: not yet."
            }
          >
            {(control) => (
              <Select {...control} disabled={Boolean(locked)}>
                <Options options={PLANNED_TYPES} />
              </Select>
            )}
          </FormField>
          <FormField form={form} name="ownerId" label="Owner" required>
            {(control) => (
              <Select {...control}>
                {planned && !planned.owner && (
                  <option value="">Choose a person</option>
                )}
                <Options options={withOwner(reps.options, planned?.owner)} />
              </Select>
            )}
          </FormField>
        </FieldGrid>
        <FormField form={form} name="why" label="Why it waits">
          {(control) => <Textarea {...control} rows={2} />}
        </FormField>
        <FormField form={form} name="nextStep" label="Next step">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormError message={errors.root?.message} />
      </Dialog>
      {companyField.dialog}
    </>
  );
}
