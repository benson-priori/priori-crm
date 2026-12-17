import type { ReactNode } from "react";

import { Badge } from "@/components/ui/Badge";
import { DataTable } from "@/components/ui/DataTable";
import { inMenuOrder, moduleName } from "@/lib/modules";
import type { ModuleState } from "@/services/owner";

/** The modules of an organisation, and whether each is on. */
export function ModuleTable({
  modules,
  actions,
}: {
  modules: readonly ModuleState[];
  /** At the end of a row, for someone who can change it. */
  actions?: (module: ModuleState) => ReactNode;
}) {
  return (
    <DataTable
      label="Modules"
      rows={inMenuOrder(modules)}
      rowKey={({ moduleKey }) => moduleKey}
      columns={[
        {
          key: "name",
          header: "Module",
          cell: ({ moduleKey }) => moduleName(moduleKey),
        },
        {
          key: "state",
          header: "State",
          align: "end",
          cell: ({ enabled, essential }) =>
            essential ? (
              <Badge tone="neutral">Always on</Badge>
            ) : (
              <Badge tone={enabled ? "ok" : "warn"}>
                {enabled ? "On" : "Off"}
              </Badge>
            ),
        },
      ]}
      {...(actions && { actions })}
    />
  );
}
