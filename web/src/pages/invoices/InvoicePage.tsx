import { HandCoins, Mail, Pencil } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { customerStatementPage } from "@/components/customers/customer-statement";
import {
  DocumentView,
  StatusSteps,
  Timeline,
} from "@/components/documents/DocumentView";
import { ExchangeRateCard } from "@/components/documents/ExchangeRateCard";
import { PartyCard } from "@/components/documents/PartyCard";
import { PaymentsCard } from "@/components/payments/PaymentsCard";
import { RECEIVED } from "@/components/payments/sides";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Facts, FigureStrip } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { invoiceAllows, useInvoiceActions } from "@/hooks/useInvoiceActions";
import { useResource } from "@/hooks/useResource";
import { isNegative, subtractAmounts } from "@/lib/numbers";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import { getInvoice, setExchangeRate, type Invoice } from "@/services/invoices";

export default function InvoicePage() {
  const { id = "" } = useParams();
  const invoice = useResource(`invoices/${id}`, (signal) =>
    getInvoice(id, signal)
  );
  return (
    <ResourceView resource={invoice}>
      {(data) => <InvoiceRecord invoice={data} onChanged={invoice.reload} />}
    </ResourceView>
  );
}

function InvoiceRecord({
  invoice,
  onChanged,
}: {
  invoice: Invoice;
  onChanged: () => void;
}) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const { manager, busy, items, dialogs, email, pay } = useInvoiceActions({
    onChanged,
    onDeleted: () => void navigate("/invoices", { replace: true }),
  });
  const { currency, customer, status, balance_due: balance } = invoice;
  const allows = invoiceAllows(invoice, manager);
  const credit = isNegative(balance);
  const issued = status !== "draft" && status !== "canceled";
  const settled = status === "paid";

  return (
    <>
      <PageHeader
        title={invoice.invoice_reference}
        badge={
          <>
            <StatusBadge
              kind="invoice"
              status={status as StatusOf<"invoice">}
            />
            {invoice.email_status === "failed" && (
              <Badge tone="bad">Email failed</Badge>
            )}
          </>
        }
        description={customer.display_name}
        actions={
          <>
            {status === "draft" && (
              <ButtonLink icon={Pencil} to={`/invoices/${invoice.id}/edit`}>
                Edit
              </ButtonLink>
            )}
            {allows.email && (
              <Button
                icon={Mail}
                variant={issued ? "secondary" : "primary"}
                onClick={() => email(invoice)}
              >
                Email
              </Button>
            )}
            {allows.pay && (
              <Button
                icon={HandCoins}
                variant={settled ? "secondary" : "primary"}
                onClick={() => pay(invoice)}
              >
                Record payment
              </Button>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${invoice.invoice_reference}`}
              items={items(invoice)}
            />
          </>
        }
      />
      <div aria-busy={Boolean(busy)}>
        {status !== "canceled" && (
          <StatusSteps
            steps={["Draft", "Sent", "Paid"]}
            done={status === "draft" ? 1 : settled ? 3 : 2}
          />
        )}
        <FigureStrip
          label="Amounts"
          figures={[
            {
              label: "Total",
              value: <Money amount={invoice.total_due} currency={currency} />,
            },
            {
              label: "Received",
              value: <Money amount={invoice.amount_paid} currency={currency} />,
            },
            credit
              ? {
                  label: "Customer credit",
                  value: (
                    <Money
                      amount={subtractAmounts("0", balance)}
                      currency={currency}
                    />
                  ),
                  note: "Paid above the total",
                  tone: "ok",
                }
              : {
                  label: "Balance",
                  value: issued ? (
                    <Money amount={balance} currency={currency} />
                  ) : (
                    "—"
                  ),
                  tone: status === "overdue" ? "bad" : undefined,
                },
            {
              label: "Due",
              value: <DateText value={invoice.due_date} />,
              note: issued && !settled && <DueText date={invoice.due_date} />,
            },
          ]}
        />
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
          <DocumentView
            document={invoice}
            details={
              <Facts
                facts={[
                  {
                    label: "Invoice date",
                    value: <DateText value={invoice.transaction_date} />,
                  },
                  { label: "Currency", value: currency },
                  {
                    label: "Their order or RFQ number",
                    value: invoice.rfq_number,
                  },
                  {
                    label: "Made from",
                    value: invoice.quote_id && can(SECTIONS.quotes) && (
                      <Link
                        to={`/quotes/${invoice.quote_id}`}
                        className="text-accent hover:underline"
                      >
                        a quote
                      </Link>
                    ),
                  },
                ]}
              />
            }
          />
          <div className="flex min-w-0 flex-col gap-4">
            {(issued || Boolean(invoice.voided_payments?.length)) && (
              <PaymentsCard
                side={RECEIVED}
                document={invoice}
                onAdd={allows.pay ? () => pay(invoice) : undefined}
                onChanged={onChanged}
              />
            )}
            <PartyCard
              title="Customer"
              {...(can(SECTIONS.customers) &&
                customer.status !== "deleted" && {
                  to: `/customers/${customer.id}`,
                  statement: customerStatementPage(customer.id),
                })}
              name={customer.display_name}
              code={customer.customer_code}
              email={customer.email}
              phone={customer.phone}
              square={customer.customer_type === "business"}
            />
            {currency !== "KES" && (
              <ExchangeRateCard
                document={{
                  ...invoice,
                  noun: "invoice",
                  reference: invoice.invoice_reference,
                  save: (rate) => setExchangeRate(invoice, rate),
                }}
                onChanged={onChanged}
              />
            )}
            <Card title="History">
              <Timeline
                events={[
                  { label: "Made", at: invoice.created_at },
                  { label: "Sent", at: invoice.sent_at },
                  { label: "Paid", at: invoice.paid_at },
                  { label: "Cancelled", at: invoice.canceled_at },
                ]}
              />
            </Card>
          </div>
        </div>
      </div>
      {dialogs}
    </>
  );
}
