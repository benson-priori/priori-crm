import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import {
  VendorBasics,
  VendorBilling,
  VendorMore,
} from "@/components/vendors/VendorFields";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Card } from "@/components/ui/Page";
import { FormError } from "@/components/ui/States";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { camelPath, submitWith } from "@/lib/forms";
import {
  vendorSchema,
  type VendorForm,
  type VendorValues,
} from "@/lib/vendors/form";

/** The whole vendor form, for adding and for editing one. */
export function VendorEditor({
  opened,
  isNew = false,
  saveLabel,
  cancelTo,
  save,
}: {
  opened: VendorForm;
  isNew?: boolean;
  saveLabel: string;
  cancelTo: string;
  /** `markSaved` before leaving the page, so it does not ask about changes. */
  save: (values: VendorValues, markSaved: () => void) => Promise<void>;
}) {
  const form = useForm({
    resolver: zodResolver(vendorSchema),
    defaultValues: opened,
  });
  const { errors, isDirty, isSubmitting } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const submit = submitWith(
    form,
    (values) => save(values, markSaved),
    camelPath
  );
  return (
    <form
      noValidate
      onSubmit={(event) => void submit(event)}
      className="flex max-w-215 flex-col gap-4"
    >
      <Card title="Contact">
        <VendorBasics form={form} />
      </Card>
      <Card title="Billing">
        <VendorBilling form={form} isNew={isNew} />
      </Card>
      <Card title="About them">
        <VendorMore form={form} />
      </Card>
      <FormError message={errors.root?.message} />
      <div className="flex flex-wrap justify-end gap-2 max-sm:*:grow">
        <ButtonLink to={cancelTo}>Cancel</ButtonLink>
        <Button type="submit" variant="primary" pending={isSubmitting}>
          {saveLabel}
        </Button>
      </div>
    </form>
  );
}
