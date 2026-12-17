import {
  UnpaidDocuments,
  type UnpaidDocument,
} from "@/components/documents/UnpaidDocuments";
import { StatementSummary } from "@/components/statements/StatementSummary";
import { StatusBadge } from "@/components/ui/Badge";
import { Facts } from "@/components/ui/Facts";
import { DateText } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";
import { vendorStatement } from "@/components/vendors/vendor-statement";
import { useResource } from "@/hooks/useResource";
import { countries } from "@/lib/countries";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { termsText } from "@/lib/vendors/form";
import { useOrganisation } from "@/providers/organisation-context";
import { getUnpaidExpenses } from "@/services/expenses";
import type { Vendor } from "@/services/vendors";

export default function VendorOverview() {
  const { can } = useOrganisation();
  const { vendor } = useVendorOutlet();
  const expenses = can(SECTIONS.expenses);
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="flex min-w-0 flex-col gap-5">
        {expenses && <Unpaid vendor={vendor} />}
        <StatementSummary
          key={JSON.stringify(vendor.balances)}
          source={vendorStatement(vendor, {
            openExpenses: expenses,
            email: can({ role: "manager" }),
          })}
        />
      </div>
      <Details vendor={vendor} />
    </div>
  );
}

function Details({ vendor }: { vendor: Vendor }) {
  const country =
    countries().find(({ value }) => value === vendor.country)?.label ??
    vendor.country;
  const address = [vendor.address, vendor.city, country].filter(Boolean);
  return (
    <Card title="Details">
      <Facts
        facts={[
          { label: "Email", value: vendor.email },
          { label: "Phone", value: vendor.phone_primary },
          { label: "Second phone", value: vendor.phone_secondary },
          { label: "Website", value: vendor.website },
          { label: "KRA PIN or tax number", value: vendor.tax_id_pin },
          { label: "VAT number", value: vendor.vat_number },
          { label: "Currency", value: vendor.currency },
          {
            label: "Payment terms",
            value: termsText(vendor.payment_terms_days) ?? "As in Settings",
          },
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
          { label: "Note", value: vendor.notes },
          { label: "Added", value: <DateText value={vendor.created_at} /> },
        ]}
      />
    </Card>
  );
}

/** What is still to be paid, the earliest due first. */
function Unpaid({ vendor }: { vendor: Vendor }) {
  const { id, balances } = vendor;
  // What they are owed changes with every payment, and so does this list.
  const documents = useResource<UnpaidDocument[]>(
    `unpaid-expenses/${id}/${JSON.stringify(balances)}`,
    async (signal) =>
      (await getUnpaidExpenses(id, signal)).map((expense) => ({
        id: expense.id,
        reference: expense.expense_reference,
        note: expense.description,
        dueDate: expense.due_date,
        balance: expense.balance_due,
        currency: expense.currency,
        overdue: expense.is_overdue,
        status: (
          <StatusBadge
            kind="expense"
            status={expense.status as StatusOf<"expense">}
          />
        ),
      }))
  );
  return (
    <UnpaidDocuments
      title="Unpaid expenses"
      header="Expense"
      documents={documents}
      page={(expense) => `/expenses/${expense}`}
      nothing="You owe them nothing now."
      more={{ to: `/vendors/${id}/expenses`, label: "See all their expenses" }}
    />
  );
}
