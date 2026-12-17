import { Plus, Trash2, UserCheck, UserX } from "lucide-react";

import { Avatar } from "@/components/ui/Avatar";
import { Badge } from "@/components/ui/Badge";
import { BulkBar } from "@/components/ui/BulkBar";
import { Button, ButtonLink } from "@/components/ui/Button";
import { ListTable } from "@/components/ui/DataTable";
import { MoneyList } from "@/components/ui/Facts";
import { ListToolbar } from "@/components/ui/ListFilters";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import {
  useCustomerActions,
  type ActionCustomer,
} from "@/hooks/useCustomerActions";
import { useList } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { useSelection } from "@/hooks/useSelection";
import { plural } from "@/lib/formats";
import { partyStatus } from "@/lib/statuses";
import { useConfirm } from "@/providers/feedback-context";
import {
  activateCustomer,
  deactivateCustomer,
  deleteCustomer,
  getCustomerCounts,
  type CustomerRow,
} from "@/services/customers";

const WORDS = {
  name: (row: CustomerRow) => row.display_name,
  noun: "customer",
};

const owes = (row: CustomerRow) => (row.balances ?? []).length > 0;

const toAction = (row: CustomerRow): ActionCustomer => ({
  id: row.id,
  name: row.display_name,
  status: row.status,
  owes: owes(row),
  currency: row.currency,
});

export default function CustomersPage() {
  const list = useList<CustomerRow>("customers", { filters: ["status"] });
  const counts = useResource("customers/counts", getCustomerCounts);
  const refresh = () => {
    list.reload();
    counts.reload();
  };
  const confirm = useConfirm();
  const { busy, items, dialogs, actOnAll } = useCustomerActions({
    onChanged: refresh,
  });
  const { selected, clear, selection } = useSelection(
    list.items,
    ({ id }) => id
  );
  const count = counts.data;

  const add = (
    <ButtonLink to="/customers/new" variant="primary" icon={Plus}>
      Add customer
    </ButtonLink>
  );
  const inactive = selected.filter((row) => row.status === "inactive");
  const active = selected.filter((row) => row.status === "active");

  const run = async (done: Promise<void>) => {
    await done;
    clear();
    refresh();
  };
  const deactivateAll = async () => {
    const owing = active.filter(owes).length;
    const yes = await confirm({
      title: `Deactivate ${plural(active.length, "customer")}?`,
      body: `They cannot be put on new quotes and invoices until you activate them again.${owing ? ` ${plural(owing, "of them still owes", "of them still owe")} you money, and that stays.` : ""}`,
      confirmLabel: "Deactivate",
    });
    if (!yes) return;
    await run(
      actOnAll(active, (row) => deactivateCustomer(row.id, owes(row)), {
        ...WORDS,
        done: "deactivated",
      })
    );
  };
  const deleteAll = async () => {
    const owing = selected.filter(owes).length;
    const yes = await confirm({
      title: `Delete ${plural(selected.length, "customer")}?`,
      body: `They leave the lists and cannot be put on anything new. Their quotes, invoices and payments stay.${owing ? ` ${plural(owing, "of them still owes", "of them still owe")} you money.` : ""}`,
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    await run(
      actOnAll(
        selected,
        (row) => deleteCustomer(row.id, { force: owes(row) }),
        {
          ...WORDS,
          done: "deleted",
        }
      )
    );
  };

  return (
    <>
      <PageHeader
        title="Customers"
        description="Who you quote and bill"
        actions={add}
      />
      <ListToolbar
        list={list}
        searchLabel="Search customers"
        tabs={[
          {
            value: "",
            label: "All",
            count: count && (count.active ?? 0) + (count.inactive ?? 0),
          },
          { value: "active", label: "Active", count: count?.active },
          { value: "inactive", label: "Inactive", count: count?.inactive },
          { value: "owing", label: "Owe money", count: count?.owing },
          { value: "overdue", label: "Overdue", count: count?.overdue },
        ]}
      />
      <ListTable
        label="Customers"
        list={list}
        rowKey={({ id }) => id}
        rowLink={({ id }) => `/customers/${id}`}
        rowName={WORDS.name}
        selection={selection}
        columns={[
          {
            key: "name",
            header: "Customer",
            cell: ({ display_name, customer_code, customer_type }) => (
              <span className="flex min-w-0 items-center gap-3">
                <Avatar
                  name={display_name}
                  square={customer_type === "business"}
                />
                <span className="min-w-0 break-words">
                  {display_name}
                  <span className="block text-xs font-normal text-muted">
                    {customer_code}
                  </span>
                </span>
              </span>
            ),
          },
          {
            key: "email",
            header: "Email",
            cell: ({ email }) => (
              <span className="break-all">{email ?? "—"}</span>
            ),
          },
          { key: "phone", header: "Phone", cell: ({ phone }) => phone ?? "—" },
          {
            key: "balance",
            header: "Balance",
            align: "end",
            cell: ({ balances }) => (
              <span className="max-md:text-end">
                <MoneyList
                  amounts={(balances ?? []).map(({ currency, balance }) => ({
                    currency,
                    amount: balance,
                  }))}
                />
              </span>
            ),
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
            label={`Actions for ${row.display_name}`}
            items={items(toAction(row))}
          />
        )}
        empty={{
          title: "No customers yet",
          message: "Add the first one to write quotes and invoices for them.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      <BulkBar count={selected.length} onClear={clear}>
        <Button
          size="sm"
          icon={UserCheck}
          disabled={Boolean(busy) || inactive.length === 0}
          onClick={() =>
            void run(
              actOnAll(inactive, ({ id }) => activateCustomer(id), {
                ...WORDS,
                done: "activated",
              })
            )
          }
        >
          Activate {inactive.length || ""}
        </Button>
        <Button
          size="sm"
          icon={UserX}
          disabled={Boolean(busy) || active.length === 0}
          onClick={() => void deactivateAll()}
        >
          Deactivate {active.length || ""}
        </Button>
        <Button
          size="sm"
          variant="danger"
          icon={Trash2}
          disabled={Boolean(busy)}
          onClick={() => void deleteAll()}
        >
          Delete {selected.length}
        </Button>
      </BulkBar>
      {dialogs}
    </>
  );
}
