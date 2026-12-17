import { useNavigate, useParams } from "react-router-dom";

import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { VendorEditor } from "@/components/vendors/VendorEditor";
import { useResource } from "@/hooks/useResource";
import type { Schema } from "@/lib/schema";
import { vendorChanges, vendorToForm } from "@/lib/vendors/form";
import { useToast } from "@/providers/feedback-context";
import { getVendor, updateVendor } from "@/services/vendors";

export default function EditVendorPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const loaded = useResource(`vendors/${id}`, (signal) =>
    getVendor(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(vendor) => {
        const opened = vendorToForm(vendor);
        return (
          <>
            <PageHeader title={`Edit ${vendor.vendor_name}`} />
            <VendorEditor
              key={vendor.id}
              opened={opened}
              saveLabel="Save changes"
              cancelTo={`/vendors/${id}`}
              save={async (values, markSaved) => {
                const changes = vendorChanges(opened, values);
                if (Object.keys(changes).length > 0) {
                  await updateVendor(
                    id,
                    vendor.version,
                    changes as Schema<"VendorUpdate">
                  );
                }
                markSaved();
                toast.success("Your changes are saved.");
                void navigate(`/vendors/${id}`, { replace: true });
              }}
            />
          </>
        );
      }}
    </ResourceView>
  );
}
