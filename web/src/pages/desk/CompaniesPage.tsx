import { Plus } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { CompanyDialog } from "@/components/sales-desk/CompanyDialog";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { Avatar } from "@/components/ui/Avatar";
import { StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ListTable } from "@/components/ui/DataTable";
import { MoneyList } from "@/components/ui/Facts";
import { ListToolbar } from "@/components/ui/ListFilters";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useCompanyActions } from "@/hooks/useCompanyActions";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { useResource } from "@/hooks/useResource";
import { getCompanyCounts, type Company } from "@/services/companies";

const PATH = "/desk/companies";

export default function CompaniesPage() {
  const navigate = useNavigate();
  const list = useList<Company>("sales-desk/companies", {
    filters: ["status", "ownerId"],
  });
  const narrowing = list.narrowing(["status"]);
  const counts = useResource(
    `sales-desk/companies/counts?${JSON.stringify(narrowing)}`,
    (signal) => getCompanyCounts(narrowing, signal)
  );
  const adding = useOpenParam(ADD);
  const { items, dialogs } = useCompanyActions({
    onChanged: () => {
      list.reload();
      counts.reload();
    },
  });
  const add = (
    <Button variant="primary" icon={Plus} onClick={() => adding.open("1")}>
      Add company
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Companies"
        description="Who you sell to"
        actions={add}
      />
      <ListToolbar
        list={list}
        searchLabel="Search companies"
        tabs={[
          { value: "", label: "All", count: counts.data?.all },
          {
            value: "prospect",
            label: "Prospects",
            count: counts.data?.prospect,
          },
          {
            value: "onboarding",
            label: "Onboarding",
            count: counts.data?.onboarding,
          },
          {
            value: "customer",
            label: "Customers",
            count: counts.data?.customer,
          },
        ]}
      >
        <OwnerFilter list={list} />
      </ListToolbar>
      <ListTable
        label="Companies"
        list={list}
        rowKey={({ id }) => id}
        rowLink={({ id }) => `${PATH}/${id}`}
        columns={[
          {
            key: "name",
            header: "Company",
            cell: ({ name, industry }) => (
              <span className="flex min-w-0 items-center gap-3">
                <Avatar name={name} square />
                <span className="min-w-0 break-words">
                  {name}
                  {industry && (
                    <span className="block text-xs font-normal text-muted">
                      {industry}
                    </span>
                  )}
                </span>
              </span>
            ),
          },
          {
            key: "contact",
            header: "Contact",
            cell: ({ contact, email }) =>
              contact || email ? (
                <span className="min-w-0 break-words max-md:text-end">
                  {contact}
                  {email && (
                    <span className="block text-xs text-muted">
                      {email}
                    </span>
                  )}
                </span>
              ) : (
                "—"
              ),
          },
          {
            key: "owner",
            header: "Owner",
            cell: ({ owner }) => (
              <span className="whitespace-nowrap">{owner?.name ?? "—"}</span>
            ),
          },
          {
            key: "pipeline",
            header: "Open pipeline",
            align: "end",
            cell: ({ open_pipeline }) => (
              <span className="max-md:text-end">
                <MoneyList
                  amounts={open_pipeline.map(({ currency, value }) => ({
                    currency,
                    amount: value,
                  }))}
                />
              </span>
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge kind="company" status={status} />
            ),
          },
        ]}
        actions={(company) => (
          <ActionMenu
            label={`Actions for ${company.name}`}
            items={items(company)}
          />
        )}
        empty={{
          title: "No companies yet",
          message: "Add the first one, then track deals and quotes for it.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {dialogs}
      {adding.value && (
        <CompanyDialog
          onClose={adding.close}
          onSaved={({ id }) =>
            void navigate(`${PATH}/${id}`, { replace: true })
          }
        />
      )}
    </>
  );
}
