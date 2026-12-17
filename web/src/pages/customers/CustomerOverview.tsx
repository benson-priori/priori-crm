import { Link } from "react-router-dom";

import { BillingProfiles } from "@/components/customers/BillingProfiles";
import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { customerStatement } from "@/components/customers/customer-statement";
import { StatementSummary } from "@/components/statements/StatementSummary";
import { StatusBadge } from "@/components/ui/Badge";
import { DataTable } from "@/components/ui/DataTable";
import { Facts } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { cn } from "@/lib/cn";
import { countries } from "@/lib/countries";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import { getUnpaidInvoices } from "@/services/invoices";

export default function CustomerOverview() {
  const { can } = useOrganisation();
  const { detail, reload } = useCustomerOutlet();
  const { customer } = detail;
  const country = countries().find(
    ({ value }) => value === customer.country
  )?.label;
  const contact = [customer.first_name, customer.last_name]
    .filter(Boolean)
    .join(" ");
  const address = [
    customer.address,
    customer.address2,
    [customer.postal_code, customer.city].filter(Boolean).join(" "),
    country,
  ].filter(Boolean);

  const invoices = can(SECTIONS.invoices);
  return (
    <div
      className={cn(
        "grid items-start gap-4",
        invoices && "lg:grid-cols-[minmax(0,1fr)_20rem]"
      )}
    >
      {invoices && (
        <div className="flex min-w-0 flex-col gap-5">
          <Unpaid customerId={customer.id} />
          <StatementSummary source={customerStatement(detail)} />
        </div>
      )}
      <div className="flex min-w-0 flex-col gap-4">
        <Card title="Details">
          <Facts
            facts={[
              {
                label: "Contact",
                value: customer.customer_type === "business" && contact,
              },
              { label: "Email", value: customer.email },
              { label: "Phone", value: customer.phone },
              { label: "Website", value: customer.website },
              { label: "KRA PIN or tax number", value: customer.vat_number },
              {
                label: "Address",
                value:
                  address.length > 0 &&
                  address.map((line) => (
                    <span key={line} className="block">
                      {line}
                    </span>
                  )),
              },
              {
                label: "Added",
                value: <DateText value={customer.created_at} />,
              },
            ]}
          />
        </Card>
        <BillingProfiles customer={customer} onChanged={reload} />
      </div>
    </div>
  );
}

const SHOWN = 10;

/** What is still to be paid, the earliest due first. */
function Unpaid({ customerId }: { customerId: string }) {
  const unpaid = useResource(`unpaid/${customerId}`, (signal) =>
    getUnpaidInvoices(customerId, signal)
  );
  return (
    <section aria-labelledby="unpaid" className="min-w-0">
      <h2 id="unpaid" className="mb-2.5">
        Unpaid invoices
      </h2>
      <ResourceView resource={unpaid}>
        {(invoices) =>
          invoices.length === 0 ? (
            <div className="rounded-card bg-surface shadow-card">
              <EmptyState
                title="Nothing to be paid"
                message="They owe nothing now."
              />
            </div>
          ) : (
            <>
              <DataTable
                label="Unpaid invoices"
                rows={invoices.slice(0, SHOWN)}
                rowKey={({ id }) => id}
                rowLink={({ id }) => `/invoices/${id}`}
                flagged={({ status }) => status === "overdue"}
                columns={[
                  {
                    key: "number",
                    header: "Invoice",
                    cell: ({ invoice_reference }) => invoice_reference,
                  },
                  {
                    key: "due",
                    header: "Due",
                    cell: ({ due_date }) => (
                      <span className="max-md:text-end">
                        <DateText value={due_date} />
                        <span className="block">
                          <DueText date={due_date} />
                        </span>
                      </span>
                    ),
                  },
                  {
                    key: "balance",
                    header: "Balance",
                    align: "end",
                    cell: ({ balance_due, currency }) => (
                      <Money amount={balance_due} currency={currency} />
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    cell: ({ status }) => (
                      <StatusBadge
                        kind="invoice"
                        status={status as StatusOf<"invoice">}
                      />
                    ),
                  },
                ]}
              />
              {invoices.length > SHOWN && (
                <Link
                  to={`/customers/${customerId}/invoices`}
                  className="mt-2.5 inline-block text-sm text-accent hover:underline"
                >
                  See all their invoices
                </Link>
              )}
            </>
          )
        }
      </ResourceView>
    </section>
  );
}
