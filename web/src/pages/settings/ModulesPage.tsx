import { Badge } from "@/components/ui/Badge";
import { DataTable } from "@/components/ui/DataTable";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import type { Module } from "@/lib/sections";
import { getModules, type ModuleState } from "@/services/owner";

// Every module of the contract, so a new one fails the build until it has a name.
const NAMES: Record<Module, string> = {
  auth: "Signing in",
  owner: "Settings",
  health: "System checks",
  dashboard: "Dashboard",
  customers: "Customers",
  quotes: "Quotes",
  invoices: "Invoices",
  vendors: "Vendors",
  expenses: "Expenses",
  purchase_orders: "Purchase Orders",
  statements: "Statements",
  reports: "Reports",
  sales_desk: "Sales Desk",
  deals: "Sales Desk: deals",
  nurture: "Sales Desk: future pipeline",
  products: "Sales Desk: products",
  onboarding: "Sales Desk: onboarding",
};

const nameOf = ({ moduleKey }: ModuleState) =>
  Object.hasOwn(NAMES, moduleKey) ? NAMES[moduleKey as Module] : moduleKey;

export default function ModulesPage() {
  const modules = useResource("owner/modules", getModules);
  return (
    <>
      <PageHeader
        title="Modules"
        description="The parts of the app this organisation has. The platform operator switches them on and off."
      />
      <ResourceView resource={modules}>
        {(items) => (
          <DataTable
            label="Modules"
            rows={items}
            rowKey={({ moduleKey }) => moduleKey}
            columns={[
              { key: "name", header: "Module", cell: nameOf },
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
          />
        )}
      </ResourceView>
    </>
  );
}
