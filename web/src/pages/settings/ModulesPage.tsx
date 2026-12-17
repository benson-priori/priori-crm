import { ModuleTable } from "@/components/settings/ModuleTable";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { getModules } from "@/services/owner";

export default function ModulesPage() {
  const modules = useResource("owner/modules", getModules);
  return (
    <>
      <PageHeader
        title="Modules"
        description="The parts of the app this organisation has. The platform operator switches them on and off."
      />
      <ResourceView resource={modules}>
        {(items) => <ModuleTable modules={items} />}
      </ResourceView>
    </>
  );
}
