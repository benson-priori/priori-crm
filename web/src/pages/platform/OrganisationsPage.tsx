import { Plus } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { NewOrganisationDialog } from "@/components/platform/OrganisationDialogs";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { DateText } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useOrganisationActions } from "@/hooks/useOrganisationActions";
import { useResource } from "@/hooks/useResource";
import { formatNumber } from "@/lib/formats";
import { OPERATOR, organisationStatus } from "@/lib/platform";
import { useToast } from "@/providers/feedback-context";
import { getPlatformOrganisations } from "@/services/platform";

export default function OrganisationsPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const organisations = useResource("platform/owners", getPlatformOrganisations);
  const { items, dialogs } = useOrganisationActions(organisations.reload);
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader
        title="Organisations"
        description="Open one to switch its modules on and off. Its records are not shown here."
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>
            New organisation
          </Button>
        }
      />
      <ResourceView resource={organisations}>
        {(rows) =>
          rows.length === 0 ? (
            <div className="rounded-card bg-surface shadow-card">
              <EmptyState title="No organisations yet" />
            </div>
          ) : (
            <DataTable
              label="Organisations"
              rows={rows}
              rowKey={({ id }) => id}
              rowLink={({ id }) => `${OPERATOR}/${id}`}
              refreshing={organisations.refreshing}
              columns={[
                {
                  key: "name",
                  header: "Organisation",
                  cell: ({ fullName, slug }) => (
                    <span className="min-w-0 break-words">
                      {fullName}
                      <span className="block text-xs font-normal text-muted">
                        {slug}
                      </span>
                    </span>
                  ),
                },
                {
                  key: "people",
                  header: "People",
                  align: "end",
                  cell: ({ members }) => formatNumber(members),
                },
                {
                  key: "admins",
                  header: "Admins",
                  align: "end",
                  cell: ({ admins }) => formatNumber(admins),
                },
                {
                  key: "created",
                  header: "Created",
                  cell: ({ createdAt }) =>
                    createdAt ? <DateText value={createdAt} /> : "—",
                },
                {
                  key: "status",
                  header: "Status",
                  cell: ({ status }) => {
                    const { label, tone } = organisationStatus(status);
                    return <Badge tone={tone}>{label}</Badge>;
                  },
                },
              ]}
              actions={(organisation) => (
                <ActionMenu
                  label={`Actions for ${organisation.fullName}`}
                  items={items(organisation)}
                />
              )}
            />
          )
        }
      </ResourceView>
      {adding && (
        <NewOrganisationDialog
          onClose={() => setAdding(false)}
          onSaved={({ id, fullName }) => {
            toast.success(`${fullName} is created, and its admin is invited.`);
            void navigate(`${OPERATOR}/${id}`);
          }}
        />
      )}
      {dialogs}
    </>
  );
}
