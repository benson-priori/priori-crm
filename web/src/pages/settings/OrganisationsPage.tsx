import { Plus } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { AddOrganisationDialog } from "@/components/settings/AddOrganisationDialog";
import { OrganisationsTable } from "@/components/settings/OrganisationsTable";
import { RemoveOrganisationDialog } from "@/components/settings/RemoveOrganisationDialog";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { getOrganisations } from "@/services/owner";

export default function OrganisationsPage() {
  const { reload } = useOrganisation();
  const toast = useToast();
  const organisations = useResource("owner/organisations", getOrganisations);
  const [removing, setRemoving] = useState<{ id: string; name: string }>();

  // In the address, so the switcher can open it.
  const [params, setParams] = useSearchParams();
  const adding = params.has("add");
  const setAdding = (open: boolean) =>
    setParams(open ? { add: "1" } : {}, { replace: true });

  const refresh = () => {
    organisations.reload();
    reload();
  };

  return (
    <>
      <PageHeader
        title="Organisations"
        description="Each one keeps its own records, people and settings"
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>
            Add organisation
          </Button>
        }
      />
      <ResourceView resource={organisations}>
        {(administered) => (
          <OrganisationsTable administered={administered} onRemove={setRemoving} />
        )}
      </ResourceView>
      {adding && (
        <AddOrganisationDialog
          onClose={() => setAdding(false)}
          onAdded={refresh}
        />
      )}
      {removing && (
        <RemoveOrganisationDialog
          {...removing}
          onClose={() => setRemoving(undefined)}
          onRemoved={() => {
            setRemoving(undefined);
            toast.success(`${removing.name} is removed.`);
            refresh();
          }}
        />
      )}
    </>
  );
}
