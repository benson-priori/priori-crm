import { HandCoins, Package, Receipt } from "lucide-react";
import { useState } from "react";
import { Outlet, useNavigate, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { DateText } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { Tabs } from "@/components/ui/Tabs";
import type { VendorOutlet } from "@/components/vendors/vendor-outlet";
import { useResource } from "@/hooks/useResource";
import { useVendorActions } from "@/hooks/useVendorActions";
import { amountsOf } from "@/lib/documents/totals";
import { SECTIONS } from "@/lib/sections";
import { partyStatus } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import { getExpenseTotals, getLastPayment } from "@/services/expenses";
import { getVendor } from "@/services/vendors";

export default function VendorPage() {
  const { id = "" } = useParams();
  const loaded = useResource(`vendors/${id}`, (signal) =>
    getVendor(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(vendor) => <VendorRecord vendor={vendor} reload={loaded.reload} />}
    </ResourceView>
  );
}

/** The top of a vendor's page. The open tab is below it. */
function VendorRecord({
  vendor,
  reload: reloadVendor,
}: Pick<VendorOutlet, "vendor" | "reload">) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const name = vendor.vendor_name;
  // What is owed can stay the same, as when a payment that was only credit
  // is voided, so the changes are counted.
  const [changes, setChanges] = useState(0);
  const reload = () => {
    setChanges((previous) => previous + 1);
    reloadVendor();
  };
  const { items, dialogs, pay, addExpense } = useVendorActions({
    onChanged: reload,
    onDeleted: () => void navigate("/vendors", { replace: true }),
  });
  const { label, tone } = partyStatus(vendor.status);
  const expenses = can(SECTIONS.expenses);
  const orders = can(SECTIONS.purchaseOrders);
  const owed = amountsOf(vendor.balances ?? [], "unpaid").length > 0;
  const at = `/vendors/${vendor.id}`;
  const acted = {
    id: vendor.id,
    name,
    active: vendor.status === "active",
    owed,
    currency: vendor.currency,
  };

  return (
    <>
      <PageHeader
        title={name}
        badge={<Badge tone={tone}>{label}</Badge>}
        description={[vendor.vendor_code, vendor.category, vendor.currency]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <>
            {acted.active && orders && (
              <ButtonLink
                icon={Package}
                to={`/purchase-orders/new?vendor=${vendor.id}`}
              >
                New order
              </ButtonLink>
            )}
            {acted.active && expenses && (
              <Button icon={Receipt} onClick={() => addExpense(acted)}>
                Add expense
              </Button>
            )}
            {expenses && can({ role: "manager" }) && owed && (
              <Button icon={HandCoins} onClick={() => pay(acted)}>
                Record payment
              </Button>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${name}`}
              items={items(acted)}
            />
          </>
        }
      />
      <Figures vendor={vendor} changes={changes} expenses={expenses} />
      <div className="mb-4">
        <Tabs
          label={name}
          tabs={[
            { to: at, label: "Overview", end: true },
            ...(orders
              ? [{ to: `${at}/orders`, label: "Purchase orders" }]
              : []),
            ...(expenses
              ? [
                  { to: `${at}/expenses`, label: "Expenses" },
                  { to: `${at}/payments`, label: "Payments" },
                ]
              : []),
            { to: `${at}/statement`, label: "Statement" },
          ]}
        />
      </div>
      <Outlet context={{ vendor, changes, reload } satisfies VendorOutlet} />
      {dialogs}
    </>
  );
}

/** What is owed to them, and what was paid last. */
function Figures({
  vendor: { id, balances = [] },
  changes,
  expenses,
}: Pick<VendorOutlet, "vendor" | "changes"> & { expenses: boolean }) {
  const key = `${id}/figures#${changes}`;
  const account = useResource(expenses ? key : null, async (signal) => {
    const [totals, last] = await Promise.all([
      getExpenseTotals({ vendorId: id }, signal),
      getLastPayment(id, signal),
    ]);
    return { credit: amountsOf(totals, "credit"), last };
  });
  const overdue = amountsOf(balances, "overdue");
  const credit = account.data?.credit ?? [];
  const last = account.data?.last;
  return (
    <FigureStrip
      label="What you owe"
      figures={[
        {
          label: "You owe",
          value: <MoneyList amounts={amountsOf(balances, "unpaid")} />,
        },
        {
          label: "Overdue",
          value: <MoneyList amounts={overdue} />,
          tone: overdue.length ? "bad" : undefined,
        },
        ...(credit.length
          ? [
              {
                label: "Vendor credit",
                value: <MoneyList amounts={credit} />,
                note: "Paid above what was owed",
                tone: "ok" as const,
              },
            ]
          : []),
        ...(expenses
          ? [
              {
                label: "Last payment",
                value: <MoneyList amounts={last ? [last] : []} />,
                note: last && <DateText value={last.payment_date} />,
              },
            ]
          : []),
      ]}
    />
  );
}
