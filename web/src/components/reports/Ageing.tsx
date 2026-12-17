import { PartyFilter } from "@/components/documents/PartyFilter";
import { NoRows } from "@/components/reports/BalancesTable";
import { PartyMenu } from "@/components/reports/PartyMenu";
import { ReportFiles } from "@/components/reports/ReportFiles";
import { ReportTabs } from "@/components/reports/ReportTabs";
import { StatusBadge } from "@/components/ui/Badge";
import { CurrencySwitch } from "@/components/ui/CurrencySwitch";
import { DataTable, ListTable } from "@/components/ui/DataTable";
import { FigureStrip } from "@/components/ui/Facts";
import { AmountText, DateText, Money } from "@/components/ui/Figures";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { ResourceView } from "@/components/ui/States";
import { useKept } from "@/hooks/useKept";
import { useList } from "@/hooks/useList";
import { usePageLink } from "@/hooks/usePageLink";
import { useReportChoice } from "@/hooks/useReportChoice";
import { useResource } from "@/hooks/useResource";
import { cn } from "@/lib/cn";
import { plural } from "@/lib/formats";
import { isZero } from "@/lib/numbers";
import type { Query } from "@/lib/query";
import { AGES, dueDatesOf, type Age } from "@/lib/reports/ageing";
import { SECTIONS } from "@/lib/sections";
import {
  getReport,
  type AgedPayables,
  type AgedReceivables,
} from "@/services/reports";

type Ages = Record<Age | "total", string>;
type Party = Ages & { id: string; name: string };

interface Aged {
  currency: string;
  asOf: string;
  totals: Ages;
  parties: readonly Party[];
}

const SIDES = {
  customer: {
    title: "Aged receivables",
    description: "What customers owe today, by how late it is",
    section: SECTIONS.salesReport,
    parties: SECTIONS.customers,
    documents: SECTIONS.invoices,
    path: "reports/aged-receivables",
    filter: "customerId",
    header: "Customer",
    kind: "invoice",
    statuses: ["sent", "partial", "overdue"],
    load: async (query: Query, signal: AbortSignal): Promise<Aged> => {
      const report = await getReport<AgedReceivables>(
        "reports/aged-receivables",
        query,
        signal
      );
      return {
        currency: report.currency,
        asOf: report.as_of_date,
        totals: report.totals as Ages,
        parties: report.customers.map(
          ({ customer_id: id, customer_name: name, ...ages }) => ({
            ...(ages as Ages),
            id,
            name,
          })
        ),
      };
    },
  },
  vendor: {
    title: "Aged payables",
    description: "What you owe vendors today, by how late it is",
    section: SECTIONS.purchasesReport,
    parties: SECTIONS.vendors,
    documents: SECTIONS.expenses,
    path: "reports/aged-payables",
    filter: "vendorId",
    header: "Vendor",
    kind: "expense",
    statuses: ["pending", "partial", "overdue"],
    load: async (query: Query, signal: AbortSignal): Promise<Aged> => {
      const report = await getReport<AgedPayables>(
        "reports/aged-payables",
        query,
        signal
      );
      return {
        currency: report.currency,
        asOf: report.as_of_date,
        totals: report.totals as Ages,
        parties: report.vendors.map(
          ({ vendor_id: id, vendor_name: name, ...ages }) => ({
            ...(ages as Ages),
            id,
            name,
          })
        ),
      };
    },
  },
} as const;

type Side = keyof typeof SIDES;

/** What is owed today, split by how many days it is overdue. */
export function Ageing({ side }: { side: Side }) {
  const { title, description, section, path, filter, load } = SIDES[side];
  const state = useReportChoice();
  const { choice, choose } = state;
  const query = { currency: choice.currency, [filter]: state.filter(filter) };
  const loaded = useResource(`${path}?${JSON.stringify(query)}`, (signal) =>
    load(query, signal)
  );
  const shown = useKept(loaded.data, path);
  return (
    <>
      <PageHeader
        title={title}
        description={description}
        actions={
          <ReportFiles
            path={path}
            query={query}
            title={title}
            disabled={!loaded.data}
          />
        }
      />
      <ReportTabs section={section} party={filter} state={state} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <PartyFilter party={side} list={state} />
        <div className="md:ms-auto">
          <CurrencySwitch
            value={choice.currency}
            onChange={(currency) => choose({ currency })}
          />
        </div>
      </div>
      {shown && !loaded.error ? (
        <div
          aria-busy={!loaded.data}
          className={cn("transition-opacity", !loaded.data && "opacity-60")}
        >
          <Body side={side} aged={shown} query={query} />
        </div>
      ) : (
        <div className="rounded-card bg-surface shadow-card">
          <ResourceView resource={loaded}>{() => null}</ResourceView>
        </div>
      )}
    </>
  );
}

function Body({
  side,
  aged: { currency, asOf, totals, parties },
  query,
}: {
  side: Side;
  aged: Aged;
  query: Query;
}) {
  const link = usePageLink();
  const { filter, header, statuses, documents, kind, title, ...of } =
    SIDES[side];
  const party = query[filter] as string | undefined;
  /** The unpaid documents in their own list, of everyone or of one party. */
  const unpaid = (id: string | undefined, more: Query = {}) => {
    const narrowed = { statuses, currency, dateTo: asOf, ...more };
    return id
      ? link(documents) && link(of.parties, narrowed, `/${id}${documents.path}`)
      : link(documents, narrowed);
  };

  return (
    <>
      <FigureStrip
        label={title}
        figures={[
          {
            label: "Total owed",
            value: <Money amount={totals.total} currency={currency} />,
            note: (
              <>
                On <DateText value={asOf} />
              </>
            ),
            to: unpaid(party),
          },
          ...AGES.map(({ key, label, days }) => ({
            label,
            value: <Money amount={totals[key]} currency={currency} />,
            tone:
              key !== "current" && !isZero(totals[key])
                ? ("bad" as const)
                : undefined,
            to: unpaid(party, dueDatesOf(days, asOf)),
          })),
        ]}
      />
      {parties.length === 0 ? (
        <NoRows
          title="Nothing is owed"
          message={`There is nothing left to pay in ${currency}.`}
        />
      ) : (
        <>
          <h2 className="mb-2">
            By {side}, in {currency}
          </h2>
          <DataTable
            label={`${title} by ${side}`}
            rows={parties}
            rowKey={({ id }) => id}
            {...(link(documents) &&
              link(of.parties) && {
                rowLink: ({ id }: Party) => unpaid(id) ?? "",
              })}
            columns={[
              {
                key: "name",
                header,
                cell: ({ name }) => <span className="break-words">{name}</span>,
              },
              ...[...AGES, { key: "total" as const, label: "Total" }].map(
                ({ key, label }) => ({
                  key,
                  header: label,
                  align: "end" as const,
                  total: <AmountText amount={totals[key]} />,
                  cell: (row: Party) => <AmountText amount={row[key]} />,
                })
              ),
            ]}
            {...(link(of.parties) && {
              actions: ({ id, name }: Party) => (
                <PartyMenu side={side} id={id} name={name} />
              ),
            })}
          />
          <h2 className="mt-5 mb-2">Unpaid {kind}s</h2>
          <UnpaidList side={side} query={query} total={totals.total} />
        </>
      )}
    </>
  );
}

/** One unpaid invoice or expense. Each side names some things its own way. */
interface Unpaid {
  /** Of an invoice. */
  id?: string;
  /** Of an expense. */
  source_id?: string;
  customer_name?: string;
  vendor_name?: string;
  reference: string;
  due_date: string;
  status: string;
  total_due: string;
  balance_due: string;
  days_overdue: number;
}

function UnpaidList({
  side,
  query,
  total,
}: {
  side: Side;
  query: Query;
  total: string;
}) {
  const link = usePageLink();
  const { path, header, kind, documents } = SIDES[side];
  const list = useList<Unpaid>(`${path}/detail`, { fixed: query });
  const idOf = ({ id, source_id }: Unpaid) => id ?? source_id ?? "";
  return (
    <>
      <ListTable
        label={`Unpaid ${kind}s`}
        list={list}
        rowKey={idOf}
        {...(link(documents) && {
          rowLink: (row: Unpaid) => `${documents.path}/${idOf(row)}`,
        })}
        flagged={({ days_overdue }) => days_overdue > 0}
        columns={[
          {
            key: "reference",
            header: kind === "invoice" ? "Invoice" : "Expense",
            cell: ({ reference }) => (
              <span className="whitespace-nowrap">{reference}</span>
            ),
          },
          {
            key: "party",
            header,
            cell: ({ customer_name, vendor_name }) => (
              <span className="min-w-0 break-words">
                {customer_name ?? vendor_name}
              </span>
            ),
          },
          {
            key: "due",
            header: "Due",
            cell: ({ due_date }) => <DateText value={due_date} />,
          },
          {
            key: "late",
            header: "Overdue",
            cell: ({ days_overdue }) =>
              days_overdue > 0 ? (
                <span className="text-bad">{plural(days_overdue, "day")}</span>
              ) : (
                "—"
              ),
          },
          {
            key: "total",
            header: "Total",
            align: "end",
            cell: ({ total_due }) => <AmountText amount={total_due} />,
          },
          {
            key: "balance",
            header: "Balance",
            align: "end",
            total: <AmountText amount={total} />,
            cell: ({ balance_due }) => (
              <span className="text-head">
                <AmountText amount={balance_due} />
              </span>
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge kind={kind} status={status as "paid"} />
            ),
          },
        ]}
        empty={{ title: "Nothing is owed" }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} stay />
    </>
  );
}
