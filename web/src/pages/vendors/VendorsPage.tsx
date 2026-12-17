import { Plus } from "lucide-react";

import { Avatar } from "@/components/ui/Avatar";
import { Badge } from "@/components/ui/Badge";
import { ButtonLink } from "@/components/ui/Button";
import { ListTable } from "@/components/ui/DataTable";
import { MoneyList } from "@/components/ui/Facts";
import { Money } from "@/components/ui/Figures";
import { FilterSelect, ListToolbar } from "@/components/ui/ListFilters";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { useVendorActions } from "@/hooks/useVendorActions";
import { amountsOf } from "@/lib/documents/totals";
import { partyStatus } from "@/lib/statuses";
import { CATEGORY_OPTIONS } from "@/lib/vendors/form";
import { getVendorCounts, type VendorRow } from "@/services/vendors";

export default function VendorsPage() {
  const list = useList<VendorRow>("vendors", {
    filters: ["status", "category"],
  });
  const counts = useResource("vendors/counts", getVendorCounts);
  const { items, dialogs } = useVendorActions({
    onChanged: () => {
      list.reload();
      counts.reload();
    },
  });
  const count = counts.data;
  const add = (
    <ButtonLink to="/vendors/new" variant="primary" icon={Plus}>
      Add vendor
    </ButtonLink>
  );
  return (
    <>
      <PageHeader
        title="Vendors"
        description="Who you buy from, and what you owe them"
        actions={add}
      />
      <ListToolbar
        list={list}
        searchLabel="Search vendors"
        tabs={[
          { value: "", label: "All", count: count?.all },
          { value: "active", label: "Active", count: count?.active },
          { value: "inactive", label: "Inactive", count: count?.inactive },
          { value: "owing", label: "You owe", count: count?.owing },
          { value: "overdue", label: "Overdue", count: count?.overdue },
        ]}
      >
        <FilterSelect
          list={list}
          name="category"
          label="Category"
          all="All categories"
          options={CATEGORY_OPTIONS}
        />
      </ListToolbar>
      <ListTable
        label="Vendors"
        list={list}
        rowKey={({ id }) => id}
        rowLink={({ id }) => `/vendors/${id}`}
        columns={[
          {
            key: "name",
            header: "Vendor",
            cell: ({ vendor_name, vendor_code, currency }) => (
              <span className="flex min-w-0 items-center gap-3">
                <Avatar name={vendor_name} square />
                <span className="min-w-0 break-words">
                  {vendor_name}
                  <span className="block text-xs font-normal text-muted">
                    {[vendor_code, currency].filter(Boolean).join(" · ")}
                  </span>
                </span>
              </span>
            ),
          },
          {
            key: "category",
            header: "Category",
            cell: ({ category }) => category,
          },
          {
            key: "contact",
            header: "Contact",
            cell: ({ email, phone_primary }) =>
              email || phone_primary ? (
                <span className="min-w-0 max-md:text-end">
                  <span className="break-all">{email ?? phone_primary}</span>
                  {email && phone_primary && (
                    <span className="block text-xs text-muted">
                      {phone_primary}
                    </span>
                  )}
                </span>
              ) : (
                "—"
              ),
          },
          {
            key: "owed",
            header: "You owe",
            align: "end",
            cell: ({ balances = [] }) => {
              const overdue = amountsOf(balances, "overdue");
              return (
                <span className="max-md:text-end">
                  <MoneyList amounts={amountsOf(balances, "unpaid")} />
                  {overdue.map(({ currency, amount }) => (
                    <span key={currency} className="block text-xs text-bad">
                      <Money amount={amount} currency={currency} /> overdue
                    </span>
                  ))}
                </span>
              );
            },
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => {
              const { label, tone } = partyStatus(status);
              return <Badge tone={tone}>{label}</Badge>;
            },
          },
        ]}
        actions={(row) => (
          <ActionMenu
            label={`Actions for ${row.vendor_name}`}
            items={items({
              id: row.id,
              name: row.vendor_name,
              active: row.is_active,
              owed: amountsOf(row.balances ?? [], "unpaid").length > 0,
              currency: row.balances?.[0]?.currency,
            })}
          />
        )}
        empty={{
          title: "No vendors yet",
          message: "Add the first one to record what you order and owe.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {dialogs}
    </>
  );
}
