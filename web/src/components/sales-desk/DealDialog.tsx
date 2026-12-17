import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { FollowUpFields } from "@/components/sales-desk/FollowUpFields";
import { WithReps, type Reps } from "@/components/sales-desk/WithReps";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid, Fieldset } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { useCompanyField } from "@/hooks/useCompanyField";
import { camelPath, submitWith } from "@/lib/forms";
import {
  dealChanges,
  dealSchema,
  dealToForm,
  newDeal,
} from "@/lib/sales-desk/deal-form";
import { STAGE_OPTIONS } from "@/lib/sales-desk/deals";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import type { Company } from "@/services/companies";
import { createDeal, updateDeal, type Deal } from "@/services/deals";

interface Props {
  /** The deal to change. A new one when left out. */
  deal?: Deal | undefined;
  /** Who a new one is for, when it starts from their page. */
  company?: Company | undefined;
  onClose: () => void;
  onSaved: (deal: Deal) => void;
}

/** Adds a deal to the pipeline, or changes one. */
export function DealDialog(props: Props) {
  return (
    <WithReps title="Deal" onClose={props.onClose}>
      {(reps) => <DealForm {...props} reps={reps} />}
    </WithReps>
  );
}

function DealForm({ deal, company, onClose, onSaved, reps }: Props & { reps: Reps }) {
  const { context } = useOrganisation();
  const toast = useToast();
  /** A currency that was turned off cannot be used for anything new. */
  const usable = (code: string | undefined) =>
    code && context.currencies.includes(code)
      ? code
      : context.reportingCurrency;
  const opened = deal
    ? dealToForm(deal)
    : newDeal(context.reportingDate, {
        companyId: company?.id ?? "",
        currency: usable(company?.currency),
        ownerId: company?.owner?.id ?? reps.mine,
      });
  const form = useForm({
    resolver: zodResolver(dealSchema),
    defaultValues: opened,
  });
  const { errors, isSubmitting } = form.formState;
  const locked = deal?.has_quotes
    ? "Fixed, because the deal has quotes."
    : undefined;
  const at = deal?.company ?? company;
  const companyField = useCompanyField({
    opened: at && { id: at.id, label: at.name },
    locked,
    onChoose: ({ id, currency, owner }) => {
      form.setValue("companyId", id, { shouldValidate: true });
      if (deal) return;
      form.setValue("currency", usable(currency));
      if (owner) form.setValue("ownerId", owner.id);
    },
  });
  const submit = submitWith(
    form,
    async (values) => {
      const saved = deal
        ? await updateDeal(deal, dealChanges(opened, values))
        : await createDeal(values);
      toast.success(
        deal ? "Your changes are saved." : `${saved.deal_number} is added.`
      );
      onSaved(saved);
    },
    camelPath
  );
  const currencies = [
    ...new Set([...context.currencies, ...(deal ? [deal.currency] : [])]),
  ];
  const open = !deal || deal.status === "open";

  return (
    <>
      <Dialog
        title={deal ? `Edit ${deal.deal_number}` : "Add deal"}
        wide
        onClose={onClose}
        busy={isSubmitting}
        onSubmit={(event) => void submit(event)}
        footer={
          <DialogActions
            confirmLabel={deal ? "Save changes" : "Add deal"}
            onCancel={onClose}
            pending={isSubmitting}
          />
        }
      >
        {companyField.field(errors.companyId?.message)}
        <FormField form={form} name="name" label="What you are selling" required>
          {(control) => (
            <Input
              {...control}
              autoComplete="off"
              placeholder="Business Premium for the head office"
            />
          )}
        </FormField>
        <FieldGrid>
          <FormField form={form} name="value" label="Value a year">
            {(control) => (
              <Input
                {...control}
                inputMode="decimal"
                placeholder="0.00"
                className="figures"
              />
            )}
          </FormField>
          <FormField form={form} name="currency" label="Currency" hint={locked}>
            {(control) => (
              <Select {...control} disabled={Boolean(locked)}>
                <Options
                  options={currencies.map((value) => ({ value, label: value }))}
                />
              </Select>
            )}
          </FormField>
          <FormField
            form={form}
            name="expectedClose"
            label="Expected close"
            required
          >
            {(control) => <Input {...control} type="date" />}
          </FormField>
          <FormField form={form} name="ownerId" label="Owner" required>
            {(control) => (
              <Select {...control}>
                <Options
                  options={
                    deal && !reps.people.some(({ id }) => id === deal.owner.id)
                      ? [
                          { value: deal.owner.id, label: deal.owner.name },
                          ...reps.options,
                        ]
                      : reps.options
                  }
                />
              </Select>
            )}
          </FormField>
          {open && (
            <>
              <FormField form={form} name="stage" label="Stage">
                {(control) => (
                  <Select {...control}>
                    <Options options={STAGE_OPTIONS} />
                  </Select>
                )}
              </FormField>
              <FormField
                form={form}
                name="probability"
                label="Chance of winning (%)"
                hint="Leave it empty to follow the stage."
              >
                {(control) => (
                  <Input {...control} inputMode="numeric" className="figures" />
                )}
              </FormField>
            </>
          )}
        </FieldGrid>
        <FormField form={form} name="description" label="Description">
          {(control) => <Textarea {...control} rows={2} />}
        </FormField>
        {!deal && (
          <Fieldset legend="Next follow-up (optional)">
            <FollowUpFields
              register={(name) => form.register(`followUp.${name}`)}
              errors={errors.followUp}
            />
          </Fieldset>
        )}
        <FormError message={errors.root?.message} />
      </Dialog>
      {companyField.dialog}
    </>
  );
}
