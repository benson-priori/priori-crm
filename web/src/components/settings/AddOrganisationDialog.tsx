import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { ApiError } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import { SETTINGS_PAGES } from "@/lib/settings/pages";
import { companySchema } from "@/lib/settings/schemas";
import { useAuth } from "@/providers/auth-context";
import { useToast } from "@/providers/feedback-context";
import { addOrganisation } from "@/services/owner";

const schema = companySchema.pick({ fullName: true });

/** Adds an organisation and moves to it, to fill in the rest. */
export function AddOrganisationDialog({
  onClose,
  onAdded,
}: {
  onClose: () => void;
  /** It exists, even if moving to it then fails. */
  onAdded: () => void;
}) {
  const { switchTo } = useAuth();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { fullName: "" },
  });
  const { errors, isSubmitting } = form.formState;

  const submit = submitWith(
    form,
    async ({ fullName }) => {
      const added = await addOrganisation(fullName).catch((error: unknown) => {
        // The name is taken; the API does not say which field that is about.
        throw error instanceof ApiError && error.status === 409
          ? error.about("fullName")
          : error;
      });
      try {
        await switchTo(added.id, SETTINGS_PAGES.company.path);
      } catch {
        onClose();
        onAdded();
      }
      toast.success(`${added.name} is added.`);
    },
    (field) => (field === "name" ? "fullName" : field)
  );

  return (
    <Dialog
      title="Add organisation"
      onClose={onClose}
      onSubmit={(event) => void submit(event)}
      busy={isSubmitting}
      footer={
        <DialogActions
          confirmLabel="Add and switch"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <p>
        Each organisation has its own customers, vendors, documents, reports and
        people. You can switch between yours at any time.
      </p>
      <FormField
        form={form}
        name="fullName"
        label="Organisation name"
        hint="You fill in the address, logo and the rest next."
        required
      >
        {(control) => <Input {...control} autoComplete="organization" />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
