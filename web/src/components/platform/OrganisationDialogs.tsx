import { zodResolver } from "@hookform/resolvers/zod";
import type { ReactNode, SubmitEvent } from "react";
import {
  useForm,
  type FieldValues,
  type Path,
  type PathValue,
  type UseFormReturn,
} from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import {
  newOrganisationSchema,
  renameSchema,
  suggestSlug,
} from "@/lib/platform";
import {
  createPlatformOrganisation,
  updatePlatformOrganisation,
  type PlatformOrganisation,
} from "@/services/platform";

interface DialogProps {
  onClose: () => void;
  onSaved: (organisation: PlatformOrganisation) => void;
}

export function NewOrganisationDialog({ onClose, onSaved }: DialogProps) {
  const form = useForm({
    resolver: zodResolver(newOrganisationSchema),
    defaultValues: {
      name: "",
      slug: "",
      adminFirstName: "",
      adminLastName: "",
      adminEmail: "",
    },
  });
  const submit = submitWith(form, async (values) =>
    onSaved(await createPlatformOrganisation(values))
  );
  return (
    <FormDialog
      form={form}
      title="New organisation"
      confirmLabel="Create and invite"
      onClose={onClose}
      onSubmit={(event) => void submit(event)}
    >
      <NameFields form={form} suggest />
      <p>
        Its first admin gets an email to sign in, and can then add the others.
      </p>
      <FieldGrid>
        <FormField form={form} name="adminFirstName" label="First name" required>
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="adminLastName" label="Last name" required>
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
      </FieldGrid>
      <FormField form={form} name="adminEmail" label="Email" required>
        {(control) => <Input {...control} type="email" autoComplete="off" />}
      </FormField>
    </FormDialog>
  );
}

export function RenameOrganisationDialog({
  organisation,
  onClose,
  onSaved,
}: DialogProps & { organisation: PlatformOrganisation }) {
  const form = useForm({
    resolver: zodResolver(renameSchema),
    defaultValues: { name: organisation.fullName, slug: organisation.slug },
  });
  const submit = submitWith(form, async (values) =>
    onSaved(await updatePlatformOrganisation(organisation.id, values))
  );
  return (
    <FormDialog
      form={form}
      title={`Rename ${organisation.fullName}`}
      confirmLabel="Save"
      onClose={onClose}
      onSubmit={(event) => void submit(event)}
    >
      <NameFields form={form} />
    </FormDialog>
  );
}

function FormDialog<Values extends FieldValues, Output>({
  form,
  title,
  confirmLabel,
  onClose,
  onSubmit,
  children,
}: {
  form: UseFormReturn<Values, unknown, Output>;
  title: string;
  confirmLabel: string;
  onClose: () => void;
  onSubmit: (event: SubmitEvent<HTMLFormElement>) => void;
  children: ReactNode;
}) {
  const { errors, isSubmitting } = form.formState;
  return (
    <Dialog
      title={title}
      onClose={onClose}
      onSubmit={onSubmit}
      busy={isSubmitting}
      footer={
        <DialogActions
          confirmLabel={confirmLabel}
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      {children}
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}

function NameFields<Values extends { name: string; slug: string }, Output>({
  form,
  suggest = false,
}: {
  form: UseFormReturn<Values, unknown, Output>;
  /** Fill in the short name from the name, until it is typed. */
  suggest?: boolean;
}) {
  const slug = "slug" as Path<Values>;
  const { isDirty: typed } = form.getFieldState(slug, form.formState);
  return (
    <>
      <FormField
        form={form}
        name={"name" as Path<Values>}
        label="Organisation name"
        required
      >
        {(control) => (
          <Input
            {...control}
            autoComplete="off"
            onChange={(event) => {
              void control.onChange(event);
              if (!suggest || typed) return;
              form.setValue(
                slug,
                suggestSlug(event.target.value) as PathValue<Values, Path<Values>>
              );
            }}
          />
        )}
      </FormField>
      <FormField
        form={form}
        name={slug}
        label="Short name"
        hint={
          suggest
            ? "Used in links, such as acme-kenya."
            : "Used in links. Links with the old one stop opening this organisation."
        }
        required
      >
        {(control) => (
          <Input
            {...control}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
          />
        )}
      </FormField>
    </>
  );
}
