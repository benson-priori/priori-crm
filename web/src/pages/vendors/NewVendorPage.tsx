import { useNavigate } from "react-router-dom";

import { PageHeader } from "@/components/ui/Page";
import { VendorEditor } from "@/components/vendors/VendorEditor";
import { newVendor } from "@/lib/vendors/form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { createVendor } from "@/services/vendors";

export default function NewVendorPage() {
  const { context } = useOrganisation();
  const navigate = useNavigate();
  const toast = useToast();
  return (
    <>
      <PageHeader title="Add vendor" />
      <VendorEditor
        opened={newVendor(context.currencies[0] ?? "KES")}
        isNew
        saveLabel="Add vendor"
        cancelTo="/vendors"
        save={async (values, markSaved) => {
          const added = await createVendor(values);
          markSaved();
          toast.success(`${added.vendor_name} is added.`);
          void navigate(`/vendors/${added.id}`, { replace: true });
        }}
      />
    </>
  );
}
