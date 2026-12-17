import {
  Check,
  CloudUpload,
  ExternalLink,
  Mail,
  Pencil,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { StatusSteps, Timeline } from "@/components/documents/DocumentView";
import { SalesQuoteTotals } from "@/components/sales-desk/SalesQuoteTotals";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { Facts } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { usePageLink } from "@/hooks/usePageLink";
import { useResource } from "@/hooks/useResource";
import {
  salesQuoteAllows,
  useSalesQuoteActions,
} from "@/hooks/useSalesQuoteActions";
import { isZero, plainDecimal } from "@/lib/numbers";
import { SECTIONS } from "@/lib/sections";
import { getSalesQuote, type SalesQuote } from "@/services/sales-quotes";

const PATH = SECTIONS.deskQuotes.path;
const STEPS = ["draft", "sent", "accepted", "synced"];
const BILLED = {
  annual: "a user, a month, paid yearly",
  monthly: "a user, a month",
  once: "each, once",
} as const;

export default function QuotePage() {
  const { id = "" } = useParams();
  const loaded = useResource(`sales-desk/quotes/${id}`, (signal) =>
    getSalesQuote(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(quote) => (
        <QuoteRecord
          quote={quote}
          onChanged={(saved) => {
            if (saved) loaded.setData(saved);
            else loaded.reload();
          }}
        />
      )}
    </ResourceView>
  );
}

function QuoteRecord({
  quote,
  onChanged,
}: {
  quote: SalesQuote;
  onChanged: (saved?: SalesQuote) => void;
}) {
  const navigate = useNavigate();
  const link = usePageLink();
  const { busy, items, dialogs, canSync, accept, sync, email } =
    useSalesQuoteActions({
      onChanged,
      onDeleted: () => void navigate(PATH, { replace: true }),
    });
  const { currency, status, synced_quote: synced } = quote;
  const allows = salesQuoteAllows(quote);
  const pending = busy === quote.id;
  const inBusinessCentral =
    synced && link(SECTIONS.quotes, undefined, `/${synced.id}`);
  const company = link(SECTIONS.companies, undefined, `/${quote.company.id}`);

  return (
    <>
      <PageHeader
        title={quote.quote_number}
        badge={
          <>
            <StatusBadge kind="salesQuote" status={status} />
            {quote.email_status === "failed" && (
              <Badge tone="bad">Email failed</Badge>
            )}
          </>
        }
        description={`${quote.company.name} · ${quote.deal.name}`}
        actions={
          <>
            {allows.edit && (
              <ButtonLink icon={Pencil} to={`${PATH}/${quote.id}/edit`}>
                Edit
              </ButtonLink>
            )}
            {(status === "draft" || status === "sent") && (
              <Button
                icon={Mail}
                variant={status === "draft" ? "primary" : "secondary"}
                onClick={() => email(quote)}
              >
                Email
              </Button>
            )}
            {allows.answer && (
              <Button
                icon={Check}
                variant="primary"
                pending={pending}
                onClick={() => void accept(quote)}
              >
                Mark as accepted
              </Button>
            )}
            {allows.sync && canSync && (
              <Button
                icon={CloudUpload}
                variant="primary"
                pending={pending}
                onClick={() => void sync(quote)}
              >
                Sync to Business Central
              </Button>
            )}
            {inBusinessCentral && (
              <ButtonLink
                icon={ExternalLink}
                variant="primary"
                to={inBusinessCentral}
              >
                Open {synced.quote_reference}
              </ButtonLink>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${quote.quote_number}`}
              items={items(quote)}
            />
          </>
        }
      />
      {STEPS.includes(status) && (
        <StatusSteps
          steps={["Draft", "Sent", "Accepted", "In Business Central"]}
          done={STEPS.indexOf(status) + 1}
        />
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <DataTable
            label="Products"
            rows={quote.lines}
            rowKey={(line) => String(quote.lines.indexOf(line))}
            columns={[
              {
                key: "product",
                header: "Product",
                cell: (line) => line.product_name,
              },
              {
                key: "quantity",
                header: "Quantity",
                align: "end",
                cell: (line) => line.quantity.toLocaleString("en"),
              },
              {
                key: "price",
                header: "Price",
                align: "end",
                cell: (line) => (
                  <span className="max-md:text-end">
                    <Money amount={line.unit_price} currency={currency} />
                    <span className="block text-xs text-muted">
                      {BILLED[line.billing]}
                    </span>
                  </span>
                ),
              },
              {
                key: "discount",
                header: "Extra discount",
                align: "end",
                cell: (line) =>
                  isZero(line.discount_pct)
                    ? "—"
                    : `${plainDecimal(line.discount_pct)}%`,
              },
              {
                key: "total",
                header: "First year",
                align: "end",
                cell: (line) => (
                  <Money amount={line.line_total} currency={currency} />
                ),
              },
            ]}
          />
          {quote.notes && (
            <Card title="Notes">
              <p className="text-sm break-words whitespace-pre-line">
                {quote.notes}
              </p>
            </Card>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <Card title="Total">
            <SalesQuoteTotals totals={quote} />
            {!isZero(quote.annual_discount_pct) &&
              quote.lines.some(({ billing }) => billing === "annual") && (
                <p className="text-xs text-muted">
                  With {plainDecimal(quote.annual_discount_pct)}% off for paying
                  yearly
                </p>
              )}
          </Card>
          <Card title="Details">
            <Facts
              facts={[
                {
                  label: "Deal",
                  value: (
                    <Link
                      to={`${SECTIONS.pipeline.path}/${quote.deal.id}`}
                      className="text-accent hover:underline"
                    >
                      {quote.deal.deal_number}
                    </Link>
                  ),
                },
                {
                  label: "Company",
                  value: company ? (
                    <Link
                      to={company}
                      className="text-accent hover:underline"
                    >
                      {quote.company.name}
                    </Link>
                  ) : (
                    quote.company.name
                  ),
                },
                { label: "Owner", value: quote.owner.name },
                {
                  label: "Quote date",
                  value: <DateText value={quote.quote_date} />,
                },
                {
                  label: "Valid until",
                  value: (
                    <>
                      <DateText value={quote.valid_until} />
                      {(status === "draft" || status === "sent") && (
                        <span className="block">
                          <DueText date={quote.valid_until} />
                        </span>
                      )}
                    </>
                  ),
                },
                {
                  label: "In Business Central",
                  value: synced?.quote_reference,
                },
              ]}
            />
          </Card>
          <Card title="History">
            <Timeline
              events={[
                { label: "Made", at: quote.created_at },
                { label: "Sent", at: quote.sent_at },
                {
                  label: status === "declined" ? "Declined" : "Accepted",
                  at: quote.answered_at,
                },
                { label: "Synced", at: quote.synced_at },
              ]}
            />
          </Card>
        </div>
      </div>
      {dialogs}
    </>
  );
}
