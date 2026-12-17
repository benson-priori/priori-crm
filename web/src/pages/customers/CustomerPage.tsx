import { FileText, ReceiptText } from "lucide-react";
import { Outlet, useNavigate, useParams } from "react-router-dom";

import type { CustomerOutlet } from "@/components/customers/customer-outlet";
import { Badge } from "@/components/ui/Badge";
import { ButtonLink } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { Tabs } from "@/components/ui/Tabs";
import { useCustomerActions } from "@/hooks/useCustomerActions";
import { useResource } from "@/hooks/useResource";
import { amountsOf } from "@/lib/documents/totals";
import { SECTIONS } from "@/lib/sections";
import { partyStatus } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import {
  customerName,
  getCustomer,
  type CustomerDetail,
} from "@/services/customers";

export default function CustomerPage() {
  const { id = "" } = useParams();
  const loaded = useResource(`customers/${id}`, (signal) =>
    getCustomer(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(detail) => <CustomerRecord detail={detail} reload={loaded.reload} />}
    </ResourceView>
  );
}

/** The top of a customer's page. The open tab is below it. */
function CustomerRecord({
  detail,
  reload,
}: CustomerOutlet & { detail: CustomerDetail }) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const { customer, financial_summaries: money } = detail;
  const name = customerName(customer);
  const { items, dialogs } = useCustomerActions({
    onChanged: reload,
    onDeleted: () => void navigate("/customers", { replace: true }),
  });
  const unpaid = amountsOf(money, "total_unpaid");
  const overdue = amountsOf(money, "overdue");
  const credit = amountsOf(money, "credit");
  const { label, tone } = partyStatus(customer.status);
  const active = customer.status === "active";
  const quotes = can(SECTIONS.quotes);
  const invoices = can(SECTIONS.invoices);
  const at = `/customers/${customer.id}`;

  return (
    <>
      <PageHeader
        title={name}
        badge={<Badge tone={tone}>{label}</Badge>}
        description={[customer.customer_code, customer.industry]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <>
            {active && quotes && (
              <ButtonLink
                icon={FileText}
                to={`/quotes/new?customer=${customer.id}`}
              >
                New quote
              </ButtonLink>
            )}
            {active && invoices && (
              <ButtonLink
                icon={ReceiptText}
                variant="primary"
                to={`/invoices/new?customer=${customer.id}`}
              >
                New invoice
              </ButtonLink>
            )}
            {customer.status !== "deleted" && (
              <ActionMenu
                size="md"
                label={`Actions for ${name}`}
                items={items({
                  id: customer.id,
                  name,
                  status: customer.status,
                  owes: unpaid.length > 0,
                  currency: customer.currency,
                })}
              />
            )}
          </>
        }
      />
      <FigureStrip
        label="What they owe"
        figures={[
          { label: "To be paid", value: <MoneyList amounts={unpaid} /> },
          {
            label: "Overdue",
            value: <MoneyList amounts={overdue} />,
            tone: overdue.length ? "bad" : undefined,
          },
          {
            label: "Invoiced in all",
            value: <MoneyList amounts={amountsOf(money, "total_invoiced")} />,
          },
          ...(credit.length
            ? [
                {
                  label: "Customer credit",
                  value: <MoneyList amounts={credit} />,
                  note: "Paid above what was owed",
                  tone: "ok" as const,
                },
              ]
            : []),
        ]}
      />
      <div className="mb-4">
        <Tabs
          label={name}
          tabs={[
            { to: at, label: "Overview", end: true },
            ...(quotes ? [{ to: `${at}/quotes`, label: "Quotes" }] : []),
            ...(invoices
              ? [
                  { to: `${at}/invoices`, label: "Invoices" },
                  { to: `${at}/payments`, label: "Payments" },
                  { to: `${at}/statement`, label: "Statement" },
                ]
              : []),
          ]}
        />
      </div>
      <Outlet context={{ detail, reload } satisfies CustomerOutlet} />
      {dialogs}
    </>
  );
}
