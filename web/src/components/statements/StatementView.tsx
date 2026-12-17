/** A statement on the screen: an account per currency, never added together. */
import { TriangleAlert } from "lucide-react";
import { useId, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { StatementSource } from "@/components/statements/source";
import { DataTable } from "@/components/ui/DataTable";
import { Facts, FigureStrip } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";
import { cn } from "@/lib/cn";
import { formatMoney, plural } from "@/lib/formats";
import { isNegative, isZero, subtractAmounts } from "@/lib/numbers";
import {
  AGEING,
  type StatementAccount,
  type StatementData,
  type StatementEntry,
} from "@/lib/statements/account";

type Source = Pick<StatementSource, "words" | "documentPage">;

export function StatementView({
  statement,
  source,
  refreshing = false,
}: {
  statement: StatementData;
  source: Source;
  /** Another one is on its way. */
  refreshing?: boolean;
}) {
  const { accounts } = statement;
  return (
    <div
      aria-busy={refreshing}
      className={cn(
        "flex flex-col gap-8 transition-opacity",
        refreshing && "opacity-60"
      )}
    >
      {accounts.map((account) => (
        <Account
          key={account.currency}
          account={account}
          statement={statement}
          source={source}
          named={accounts.length > 1}
        />
      ))}
    </div>
  );
}

/** Shown when the unpaid documents do not explain what is owed. */
export function NotReconciled({
  account: { currency, openTotal, credit, closing },
  source: { words },
}: {
  account: StatementAccount;
  source: Source;
}) {
  const expected = subtractAmounts(openTotal, credit);
  return (
    <p
      role="alert"
      className="mb-4 flex items-start gap-3 rounded-card bg-warn-bg px-5 py-3.5 text-sm text-warn"
    >
      <TriangleAlert size={16} aria-hidden className="mt-px shrink-0" />
      <span className="min-w-0">
        <strong className="font-semibold">
          This statement does not add up.
        </strong>{" "}
        The balance is {formatMoney(closing, currency)}, but the{" "}
        {words.open.toLowerCase()}
        {isZero(credit) ? "" : " less credit"} come to{" "}
        {formatMoney(expected, currency)}. Look for a payment dated before its{" "}
        {words.noun}, and correct it before you send this.
      </span>
    </p>
  );
}

function Account({
  account,
  statement: { from, to },
  source,
  named,
}: {
  account: StatementAccount;
  statement: StatementData;
  source: Source;
  /** Say which currency it is in: there are others. */
  named: boolean;
}) {
  const id = useId();
  const { words } = source;
  const { currency, opening, closing, overdue, entries, open, credit } =
    account;
  const charges = entries.filter(({ charge }) => charge !== null).length;
  const money = (amount: string) => (
    <Money amount={amount} currency={currency} />
  );
  const nothing =
    entries.length === 0 &&
    open.length === 0 &&
    isZero(opening) &&
    isZero(credit);

  return (
    <section aria-labelledby={id} className="min-w-0">
      <h2 id={id} className={named ? "mb-2.5 text-lg" : "sr-only"}>
        Account in {currency}
      </h2>
      {!account.reconciled && (
        <NotReconciled account={account} source={source} />
      )}
      <FigureStrip
        label={`Account in ${currency}`}
        figures={[
          {
            label: "Opening balance",
            value: money(opening),
            note: (
              <>
                as at <DateText value={from} />
              </>
            ),
          },
          {
            label: words.charged,
            value: money(account.charged),
            note: plural(charges, words.noun),
          },
          {
            label: "Paid",
            value: money(account.paid),
            note: plural(entries.length - charges, "payment"),
          },
          {
            label: words.closing,
            value: money(closing),
            note: isNegative(closing) ? (
              words.inCredit
            ) : !isZero(overdue) ? (
              <span className="text-bad">{money(overdue)} overdue</span>
            ) : (
              <>
                as at <DateText value={to} />
              </>
            ),
            tone: isNegative(closing) ? "ok" : undefined,
          },
        ]}
      />
      {nothing ? (
        <div className="rounded-card bg-surface shadow-card">
          <EmptyState
            title="Nothing in this period"
            message={`There were no ${words.noun}s or payments, and nothing is owed.`}
          />
        </div>
      ) : (
        <>
          <h3 className="mb-2.5">Account activity</h3>
          <Activity account={account} from={from} to={to} source={source} />
          <div className="mt-5 grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
            <div className="min-w-0">
              <h3 className="mb-2.5">{words.open}</h3>
              <Open account={account} to={to} source={source} />
            </div>
            <Owed account={account} words={words} />
          </div>
        </>
      )}
    </section>
  );
}

/** A number that opens its document, when there is a page for it. */
function DocumentLink({
  document: { id, reference },
  source: { documentPage },
}: {
  document: { id: string; reference: string };
  source: Source;
}) {
  if (!documentPage) return reference;
  return (
    <Link to={documentPage(id)} className="text-accent hover:underline">
      {reference}
    </Link>
  );
}

function Described({
  entry: { reference, detail, payment, document },
  source,
}: {
  entry: StatementEntry;
  source: Source;
}) {
  return (
    <span className="min-w-0 break-words max-md:text-end">
      <span className="font-medium text-head">
        {payment === null && document ? (
          <DocumentLink document={document} source={source} />
        ) : (
          reference
        )}
      </span>
      {detail && <span className="text-muted"> · {detail}</span>}
      {payment !== null && document && (
        <span className="text-muted">
          {" "}
          · for <DocumentLink document={document} source={source} />
        </span>
      )}
    </span>
  );
}

interface ActivityRow {
  key: string;
  date: string;
  description: ReactNode;
  charge: string | null;
  payment: string | null;
  balance: string;
  /** The totals at the end. */
  total?: boolean;
}

/** Every entry with the balance after it, from the opening to the closing one. */
function Activity({
  account: { currency, opening, charged, paid, closing, entries },
  from,
  to,
  source,
}: {
  account: StatementAccount;
  from: string;
  to: string;
  source: Source;
}) {
  const rows: ActivityRow[] = [
    {
      key: "opening",
      date: from,
      description: "Opening balance",
      charge: null,
      payment: null,
      balance: opening,
    },
    ...entries.map((entry) => ({
      ...entry,
      description: <Described entry={entry} source={source} />,
    })),
    {
      key: "closing",
      date: to,
      description: "Closing balance",
      charge: charged,
      payment: paid,
      balance: closing,
      total: true,
    },
  ];
  const amount = (value: string | null, { total }: ActivityRow) =>
    value === null ? (
      <span className="text-muted">—</span>
    ) : (
      <Money
        amount={value}
        currency={currency}
        className={cn(total && "font-semibold text-head")}
      />
    );
  return (
    <DataTable
      label={`Account activity in ${currency}`}
      rows={rows}
      rowKey={({ key }) => key}
      columns={[
        {
          key: "date",
          header: "Date",
          cell: ({ date }) => <DateText value={date} />,
        },
        {
          key: "description",
          header: "Description",
          cell: ({ description, total }) =>
            total ? (
              <span className="font-semibold text-head">{description}</span>
            ) : (
              description
            ),
        },
        {
          key: "charge",
          header: source.words.charged,
          align: "end",
          cell: (row) => amount(row.charge, row),
        },
        {
          key: "payment",
          header: "Paid",
          align: "end",
          cell: (row) => amount(row.payment, row),
        },
        {
          key: "balance",
          header: "Balance",
          align: "end",
          cell: (row) => amount(row.balance, row),
        },
      ]}
    />
  );
}

/** What was not paid in full on the last day, the earliest due first. */
function Open({
  account: { open, currency },
  to,
  source,
}: {
  account: StatementAccount;
  to: string;
  source: Source;
}) {
  const { words } = source;
  if (open.length === 0) {
    return (
      <p className="rounded-card bg-surface px-5 py-4.5 text-sm text-muted shadow-card">
        {words.nothingOpen}
      </p>
    );
  }
  return (
    <DataTable
      label={`${words.open} in ${currency}`}
      rows={open}
      rowKey={({ id }) => id}
      flagged={({ dueDate }) => dueDate < to}
      columns={[
        {
          key: "reference",
          header: words.document,
          cell: (document) => (
            <DocumentLink document={document} source={source} />
          ),
        },
        {
          key: "date",
          header: "Date",
          cell: ({ date }) => <DateText value={date} />,
        },
        {
          key: "due",
          header: "Due",
          cell: ({ dueDate }) => (
            <span className="max-md:text-end">
              <DateText value={dueDate} />
              <span className="block">
                <DueText date={dueDate} asOf={to} />
              </span>
            </span>
          ),
        },
        {
          key: "balance",
          header: "Still to pay",
          align: "end",
          cell: ({ balance, total }) => (
            <span className="max-md:text-end">
              <Money amount={balance} currency={currency} />
              {balance !== total && (
                <span className="block text-xs text-muted">
                  of <Money amount={total} currency={currency} />
                </span>
              )}
            </span>
          ),
        },
      ]}
    />
  );
}

/** How late it is, and how the open documents and credit make the balance. */
function Owed({
  account: { currency, ageing, openTotal, credit, closing },
  words,
}: {
  account: StatementAccount;
  words: Source["words"];
}) {
  return (
    <Card title="Ageing" description="By days past the due date">
      <Facts
        facts={AGEING.map(({ bucket, label }) => ({
          label,
          value: (
            <Money
              amount={ageing[bucket]}
              currency={currency}
              className={cn(
                bucket !== "current" && !isZero(ageing[bucket]) && "text-bad"
              )}
            />
          ),
        }))}
      />
      <div className="mt-3 border-t border-line pt-3">
        <Facts
          facts={[
            {
              label: words.open,
              value: <Money amount={openTotal} currency={currency} />,
            },
            {
              label: words.credit,
              value: isZero(credit) ? null : (
                <Money
                  amount={subtractAmounts("0", credit)}
                  currency={currency}
                  className="text-ok"
                />
              ),
            },
            {
              label: words.closing,
              value: (
                <Money
                  amount={closing}
                  currency={currency}
                  className="font-semibold"
                />
              ),
            },
          ]}
        />
      </div>
    </Card>
  );
}
