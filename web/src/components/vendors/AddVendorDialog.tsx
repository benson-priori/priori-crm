import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormError } from "@/components/ui/States";
import {
  VendorBasics,
  VendorBilling,
} from "@/components/vendors/VendorFields";
import { camelPath, submitWith } from "@/lib/forms";
import { newVendor, vendorSchema } from "@/lib/vendors/form";
import { useOrganisation } from "@/providers/organisation-context";
import { createVendor, type Vendor } from "@/services/vendors";

/** Adds a vendor without leaving the order or expense being written. */
export function AddVendorDialog({
  onClose,
  onAdded,
}: {
  onClose: () => void;
  onAdded: (vendor: Vendor) => void;
}) {
  const { context } = useOrganisation();
  const form = useForm({
    resolver: zodResolver(vendorSchema),
    defaultValues: newVendor(context.currencies[0] ?? "KES"),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => onAdded(await createVendor(values)),
    camelPath
  );
  return (
    <Dialog
      title="Add vendor"
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Add vendor"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <VendorBasics form={form} />
      <VendorBilling form={form} isNew />
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
