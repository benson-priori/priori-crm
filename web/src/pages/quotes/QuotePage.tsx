import { Check, Mail, Pencil, ReceiptText } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";

import {
  DocumentView,
  StatusSteps,
  Timeline,
} from "@/components/documents/DocumentView";
import { PartyCard } from "@/components/documents/PartyCard";
import { BillingSyncNotice } from "@/components/quotes/BillingSyncNotice";
import { SalesDeskQuote } from "@/components/quotes/SalesDeskQuote";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Facts, FigureStrip } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { quoteAllows, useQuoteActions } from "@/hooks/useQuoteActions";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import { getQuote, type Quote } from "@/services/quotes";

const STEPS = ["draft", "sent", "approved", "invoiced"];

export default function QuotePage() {
  const { id = "" } = useParams();
  const quote = useResource(`quotes/${id}`, (signal) => getQuote(id, signal));
  return (
    <ResourceView resource={quote}>
      {(data) => <QuoteRecord quote={data} onChanged={quote.reload} />}
    </ResourceView>
  );
}

function QuoteRecord({
  quote,
  onChanged,
}: {
  quote: Quote;
  onChanged: () => void;
}) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const { manager, invoices, busy, items, dialogs, email, accept, convert } =
    useQuoteActions({
      onChanged,
      onDeleted: () => void navigate("/quotes", { replace: true }),
    });
  const { currency, customer, status } = quote;
  const allows = quoteAllows(quote, manager, invoices);

  return (
    <>
      <PageHeader
        title={quote.quote_reference}
        badge={
          <>
            <StatusBadge kind="quote" status={status as StatusOf<"quote">} />
            {quote.email_status === "failed" && (
              <Badge tone="bad">Email failed</Badge>
            )}
          </>
        }
        description={customer.display_name}
        actions={
          <>
            {status === "draft" && (
              <ButtonLink icon={Pencil} to={`/quotes/${quote.id}/edit`}>
                Edit
              </ButtonLink>
            )}
            {allows.email && (
              <Button
                icon={Mail}
                variant={status === "draft" ? "primary" : "secondary"}
                onClick={() => email(quote)}
              >
                Email
              </Button>
            )}
            {allows.accept && (
              <Button
                icon={Check}
                pending={busy === quote.id}
                onClick={() => void accept(quote)}
              >
                Mark as accepted
              </Button>
            )}
            {allows.convert && (
              <Button
                icon={ReceiptText}
                variant="primary"
                pending={busy === quote.id}
                onClick={() => void convert(quote)}
              >
                Make invoice
              </Button>
            )}
            {quote.related_invoice_id && invoices && (
              <ButtonLink
                to={`/invoices/${quote.related_invoice_id}`}
                icon={ReceiptText}
                variant="primary"
              >
                Open its invoice
              </ButtonLink>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${quote.quote_reference}`}
              items={items(quote)}
            />
          </>
        }
      />
      {quote.deal_id && status !== "invoiced" && status !== "expired" && (
        <BillingSyncNotice quote={quote} />
      )}
      {status !== "expired" && (
        <StatusSteps
          steps={["Draft", "Sent", "Accepted", "Invoiced"]}
          done={STEPS.indexOf(status) + 1}
        />
      )}
      <FigureStrip
        label="Amounts"
        figures={[
          {
            label: "Total",
            value: <Money amount={quote.total_due} currency={currency} />,
          },
          {
            label: "Valid until",
            value: <DateText value={quote.due_date} />,
            note: status === "sent" && <DueText date={quote.due_date} />,
            tone: status === "expired" ? "bad" : undefined,
          },
        ]}
      />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <DocumentView
          document={quote}
          details={
            <Facts
              facts={[
                {
                  label: "Quote date",
                  value: <DateText value={quote.transaction_date} />,
                },
                { label: "Currency", value: currency },
                {
                  label: "Their RFQ or RFP number",
                  value: quote.rfq_rfp_number,
                },
                {
                  label: "From the Sales Desk",
                  value: quote.deal_id && can(SECTIONS.deskQuotes) && (
                    <SalesDeskQuote
                      quoteId={quote.id}
                      dealId={quote.deal_id}
                    />
                  ),
                },
              ]}
            />
          }
        />
        <div className="flex min-w-0 flex-col gap-4">
          <PartyCard
            title="Customer"
            to={
              can(SECTIONS.customers) && customer.status !== "deleted"
                ? `/customers/${customer.id}`
                : undefined
            }
            name={customer.display_name}
            code={customer.customer_code}
            email={customer.email}
            phone={customer.phone}
            square={customer.customer_type === "business"}
          />
          <Card title="History">
            <Timeline
              events={[
                { label: "Made", at: quote.created_at },
                { label: "Sent", at: quote.sent_at },
                { label: "Accepted", at: quote.approved_at },
                { label: "Invoiced", at: quote.invoiced_at },
                { label: "Expired", at: quote.expired_at },
              ]}
            />
          </Card>
        </div>
      </div>
      {dialogs}
    </>
  );
}
