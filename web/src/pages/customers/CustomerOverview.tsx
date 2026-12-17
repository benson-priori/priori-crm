import { BillingProfiles } from "@/components/customers/BillingProfiles";
import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { customerStatement } from "@/components/customers/customer-statement";
import { SalesDeskCompany } from "@/components/customers/SalesDeskCompany";
import {
  UnpaidDocuments,
  type UnpaidDocument,
} from "@/components/documents/UnpaidDocuments";
import { StatementSummary } from "@/components/statements/StatementSummary";
import { StatusBadge } from "@/components/ui/Badge";
import { Facts } from "@/components/ui/Facts";
import { DateText } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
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
                label: "Sales Desk",
                value: can(SECTIONS.companies) && (
                  <SalesDeskCompany customer={customer} />
                ),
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

/** What is still to be paid, the earliest due first. */
function Unpaid({ customerId }: { customerId: string }) {
  const documents = useResource<UnpaidDocument[]>(`unpaid/${customerId}`, async (signal) =>
    (await getUnpaidInvoices(customerId, signal)).map((invoice) => ({
      id: invoice.id,
      reference: invoice.invoice_reference,
      dueDate: invoice.due_date,
      balance: invoice.balance_due,
      currency: invoice.currency,
      overdue: invoice.status === "overdue",
      status: (
        <StatusBadge
          kind="invoice"
          status={invoice.status as StatusOf<"invoice">}
        />
      ),
    }))
  );
  return (
    <UnpaidDocuments
      title="Unpaid invoices"
      header="Invoice"
      documents={documents}
      page={(id) => `/invoices/${id}`}
      nothing="They owe nothing now."
      more={{
        to: `/customers/${customerId}/invoices`,
        label: "See all their invoices",
      }}
    />
  );
}
