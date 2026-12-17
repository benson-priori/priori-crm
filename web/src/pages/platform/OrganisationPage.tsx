import { useParams } from "react-router-dom";

import { ModuleTable } from "@/components/settings/ModuleTable";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { useOrganisationActions } from "@/hooks/useOrganisationActions";
import { useResource } from "@/hooks/useResource";
import { plural } from "@/lib/formats";
import { moduleName } from "@/lib/modules";
import { organisationStatus } from "@/lib/platform";
import { useConfirm } from "@/providers/feedback-context";
import type { ModuleState } from "@/services/owner";
import {
  getPlatformModules,
  getPlatformOrganisations,
  setPlatformModule,
} from "@/services/platform";

export default function OrganisationPage() {
  const { id = "" } = useParams();
  const organisations = useResource("platform/owners", getPlatformOrganisations);
  const { items, dialogs } = useOrganisationActions(organisations.reload);
  return (
    <>
      <ResourceView resource={organisations}>
        {(all) => {
          const organisation = all.find((item) => item.id === id);
          if (!organisation) {
            return <EmptyState title="There is no such organisation" />;
          }
          const { fullName, slug, members, admins, status } = organisation;
          const { label, tone } = organisationStatus(status);
          return (
            <>
              <PageHeader
                title={fullName}
                badge={<Badge tone={tone}>{label}</Badge>}
                description={`${slug} · ${plural(members, "person", "people")}, ${plural(admins, "admin")}`}
                actions={
                  <ActionMenu
                    size="md"
                    label={`Actions for ${fullName}`}
                    items={items(organisation)}
                  />
                }
              />
              <Modules id={id} organisation={fullName} />
            </>
          );
        }}
      </ResourceView>
      {dialogs}
    </>
  );
}

function Modules({ id, organisation }: { id: string; organisation: string }) {
  const modules = useResource(`platform/owners/${id}/modules`, (signal) =>
    getPlatformModules(id, signal)
  );
  const confirm = useConfirm();
  const { busy, act } = useAction();

  const change = async ({ moduleKey, enabled }: ModuleState) => {
    const name = moduleName(moduleKey);
    if (enabled) {
      const closes =
        moduleKey === "sales_desk" ? "Every Sales Desk page closes" : "Its pages close";
      const yes = await confirm({
        title: `Turn off ${name} for ${organisation}?`,
        body: `${closes} for everyone there at once. Nothing is deleted: turning it on brings it all back.`,
        confirmLabel: "Turn off",
        danger: true,
      });
      if (!yes) return;
    }
    const done = await act(
      moduleKey,
      () => setPlatformModule(id, moduleKey, !enabled),
      `${name} is ${enabled ? "off" : "on"} for ${organisation}.`
    );
    if (done) modules.reload();
  };

  return (
    <section>
      <h2 className="mb-3">Modules</h2>
      <ResourceView resource={modules}>
        {(all) => (
          <ModuleTable
            modules={all}
            actions={(module) =>
              !module.essential && (
                <Button
                  size="sm"
                  className="whitespace-nowrap"
                  aria-label={`Turn ${module.enabled ? "off" : "on"} ${moduleName(module.moduleKey)}`}
                  pending={busy === module.moduleKey}
                  disabled={Boolean(busy) || modules.refreshing}
                  onClick={() => void change(module)}
                >
                  Turn {module.enabled ? "off" : "on"}
                </Button>
              )
            }
          />
        )}
      </ResourceView>
    </section>
  );
}
