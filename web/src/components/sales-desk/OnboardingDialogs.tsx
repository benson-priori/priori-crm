/** The small forms of an onboarding. */
import { zodResolver } from "@hookform/resolvers/zod";
import {
  useForm,
  type FieldErrors,
  type UseFormRegisterReturn,
} from "react-hook-form";

import { WithReps, type Reps } from "@/components/sales-desk/WithReps";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field, FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { useCompanyField } from "@/hooks/useCompanyField";
import { camelPath, submitWith } from "@/lib/forms";
import {
  newOnboarding,
  onboardingSchema,
  onboardingToForm,
  startSchema,
  taskSchema,
} from "@/lib/sales-desk/onboarding-form";
import { withOwner } from "@/lib/sales-desk/people";
import type { Option } from "@/lib/settings/options";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import type { Company } from "@/services/companies";
import {
  startOnboarding,
  updateOnboarding,
  updateTask,
  type Onboarding,
  type OnboardingTask,
} from "@/services/onboarding";

interface Props {
  onClose: () => void;
  onSaved: (onboarding: Onboarding) => void;
}

interface DatesForm {
  ownerId: string;
  startOn: string;
  targetOn: string;
}

/** Who delivers it, and between which days. */
function DatesFields({
  register,
  errors,
  people,
}: {
  register: (name: keyof DatesForm) => UseFormRegisterReturn;
  errors: FieldErrors<DatesForm>;
  people: readonly Option[];
}) {
  return (
    <>
      <Field label="Owner" required error={errors.ownerId?.message}>
        {(control) => (
          <Select {...control} {...register("ownerId")}>
            <Options options={people} />
          </Select>
        )}
      </Field>
      <FieldGrid>
        <Field label="Start" required error={errors.startOn?.message}>
          {(control) => (
            <Input {...control} {...register("startOn")} type="date" />
          )}
        </Field>
        <Field label="Go-live" required error={errors.targetOn?.message}>
          {(control) => (
            <Input {...control} {...register("targetOn")} type="date" />
          )}
        </Field>
      </FieldGrid>
    </>
  );
}

export function StartOnboardingDialog({
  company,
  ...props
}: Props & { company?: Company | undefined }) {
  return (
    <WithReps title="Start onboarding" onClose={props.onClose}>
      {(reps) => <StartForm {...props} company={company} reps={reps} />}
    </WithReps>
  );
}

function StartForm({
  company,
  reps,
  onClose,
  onSaved,
}: Props & { company: Company | undefined; reps: Reps }) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(startSchema),
    defaultValues: newOnboarding(context.reportingDate, {
      companyId: company?.id ?? "",
      ownerId: company?.owner?.id ?? reps.mine,
    }),
  });
  const { errors, isSubmitting } = form.formState;
  const companyField = useCompanyField({
    opened: company && { id: company.id, label: company.name },
    onChoose: ({ id, owner }) => {
      form.setValue("companyId", id, { shouldValidate: true });
      if (owner) form.setValue("ownerId", owner.id);
    },
  });
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await startOnboarding(values);
      toast.success(`The onboarding of ${saved.company.name} has started.`);
      onSaved(saved);
    },
    camelPath
  );
  return (
    <>
      <Dialog
        title="Start onboarding"
        wide
        onClose={onClose}
        busy={isSubmitting}
        onSubmit={(event) => void submit(event)}
        footer={
          <DialogActions
            confirmLabel="Start"
            onCancel={onClose}
            pending={isSubmitting}
          />
        }
      >
        {companyField.field(errors.companyId?.message)}
        <DatesFields
          register={(name) => form.register(name)}
          errors={errors}
          people={reps.options}
        />
        <p className="text-xs text-muted">
          The tasks come from the checklist in Settings. You can change them
          here afterwards.
        </p>
        <FormError message={errors.root?.message} />
      </Dialog>
      {companyField.dialog}
    </>
  );
}

export function EditOnboardingDialog({
  onboarding,
  ...props
}: Props & { onboarding: Onboarding }) {
  return (
    <WithReps title="Edit onboarding" onClose={props.onClose}>
      {(reps) => <EditForm {...props} onboarding={onboarding} reps={reps} />}
    </WithReps>
  );
}

function EditForm({
  onboarding,
  reps,
  onClose,
  onSaved,
}: Props & { onboarding: Onboarding; reps: Reps }) {
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(onboardingSchema),
    defaultValues: onboardingToForm(onboarding),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      const saved = await updateOnboarding(onboarding, values);
      toast.success("Your changes are saved.");
      onSaved(saved);
    },
    camelPath
  );
  const { owner } = onboarding;
  return (
    <Dialog
      title="Edit onboarding"
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Save changes"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <DatesFields
        register={(name) => form.register(name)}
        errors={errors}
        people={withOwner(reps.options, owner)}
      />
      <FormField form={form} name="notes" label="Notes">
        {(control) => <Textarea {...control} rows={4} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}

export function TaskDialog({
  onboardingId,
  task,
  onClose,
  onSaved,
}: Props & { onboardingId: string; task: OnboardingTask }) {
  const form = useForm({
    resolver: zodResolver(taskSchema),
    defaultValues: { label: task.label, note: task.note ?? "" },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => onSaved(await updateTask(onboardingId, task.id, values)),
    camelPath
  );
  return (
    <Dialog
      title="Edit task"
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
      <FormField form={form} name="label" label="Task" required>
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FormField form={form} name="note" label="Note">
        {(control) => <Textarea {...control} rows={3} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
