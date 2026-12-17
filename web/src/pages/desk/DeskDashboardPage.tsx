import { FileDown } from "lucide-react";
import { Link } from "react-router-dom";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { BarChart } from "@/components/reports/BarChart";
import {
  ActivityIcon,
  ActivityList,
} from "@/components/sales-desk/ActivityList";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { StageBars } from "@/components/sales-desk/StageBars";
import { Button } from "@/components/ui/Button";
import { CurrencySwitch } from "@/components/ui/CurrencySwitch";
import { DataTable } from "@/components/ui/DataTable";
import { FigureStrip } from "@/components/ui/Facts";
import { AmountText, DueText, Money } from "@/components/ui/Figures";
import { Options, Select } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { useFilters } from "@/hooks/useFilters";
import { useKept } from "@/hooks/useKept";
import { usePageLink } from "@/hooks/usePageLink";
import { useResource } from "@/hooks/useResource";
import { cn } from "@/lib/cn";
import { monthEnd } from "@/lib/days";
import { plural } from "@/lib/formats";
import type { Query } from "@/lib/query";
import { ACTIVITIES, LOGGED_TYPES } from "@/lib/sales-desk/activities";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadFile } from "@/services/files";
import { getDeskDashboard, type DeskDashboard } from "@/services/sales-desk";

const PERIODS = [
  { value: "month", label: "This month" },
  { value: "quarter", label: "This quarter" },
  { value: "year", label: "This year" },
  { value: "last_12_months", label: "Last 12 months" },
] as const satisfies readonly {
  value: DeskDashboard["period"];
  label: string;
}[];

/** How selling goes, and what comes next. */
export default function DeskDashboardPage() {
  const { context } = useOrganisation();
  const filters = useFilters();
  const { filter, setFilters } = filters;
  const { busy, act } = useAction();
  const period =
    PERIODS.find(({ value }) => value === filter("period"))?.value ?? "quarter";
  /** Which deals it is about. A list of them takes the same. */
  const about = {
    currency: filter("currency") ?? context.reportingCurrency,
    ownerId: filter("ownerId"),
    companyId: filter("companyId"),
  };
  const query = { ...about, period };
  const loaded = useResource(
    `sales-desk/dashboard?${JSON.stringify(query)}`,
    (signal) => getDeskDashboard(query, signal)
  );
  const shown = useKept(loaded.data, "sales-desk/dashboard");

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="How selling goes, and what comes next"
        actions={
          <Button
            icon={FileDown}
            pending={Boolean(busy)}
            onClick={() =>
              void act(
                "csv",
                () =>
                  downloadFile(
                    { path: "sales-desk/exports/dashboard", query },
                    "Sales Desk.csv"
                  ),
                ""
              )
            }
          >
            Export
          </Button>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select
          aria-label="Period"
          className="max-md:grow"
          value={period}
          onChange={(event) => setFilters({ period: event.target.value })}
        >
          <Options options={PERIODS} />
        </Select>
        <OwnerFilter list={filters} />
        <PartyFilter party="company" list={filters} />
        <div className="empty:hidden md:ms-auto">
          <CurrencySwitch
            value={about.currency}
            onChange={(currency) => setFilters({ currency })}
          />
        </div>
      </div>
      {shown && !loaded.error ? (
        <div
          aria-busy={!loaded.data}
          className={cn("transition-opacity", !loaded.data && "opacity-60")}
        >
          <Body data={shown} about={about} />
        </div>
      ) : (
        <div className="rounded-card bg-surface shadow-card">
          <ResourceView resource={loaded}>{() => null}</ResourceView>
        </div>
      )}
    </>
  );
}

const GRID = "mb-4 grid items-start gap-4";
const WIDE = "lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]";

function Body({ data, about }: { data: DeskDashboard; about: Query }) {
  const link = usePageLink();
  const { currency, pipeline, won, lost, win_rate } = data;
  const period = PERIODS.find(({ value }) => value === data.period)?.label;
  const deals = (more?: Query) =>
    link(SECTIONS.pipeline, { ...about, currency, ...more });
  const deal = (id: string, name: string) => {
    const to = link(SECTIONS.pipeline, undefined, `/${id}`);
    return to ? (
      <Link to={to} className="text-accent hover:underline">
        {name}
      </Link>
    ) : (
      name
    );
  };
  const elsewhere = Object.entries(data.other_currencies);

  return (
    <>
      <FigureStrip
        label="Key figures"
        figures={[
          {
            label: "Open pipeline",
            value: <Money amount={pipeline.value} currency={currency} />,
            note: plural(pipeline.deal_count, "open deal"),
            to: deals(),
          },
          {
            label: "Weighted pipeline",
            value: (
              <Money amount={pipeline.weighted_value} currency={currency} />
            ),
            note: "By the chance of winning each",
          },
          {
            label: `Won · ${period}`,
            value: <Money amount={won.value} currency={currency} />,
            note: [
              plural(won.deal_count, "deal"),
              win_rate !== null && `${win_rate}% win rate`,
            ]
              .filter(Boolean)
              .join(" · "),
          },
          {
            label: `Lost · ${period}`,
            value: <Money amount={lost.value} currency={currency} />,
            note: plural(lost.deal_count, "deal"),
          },
        ]}
      />
      {elsewhere.length > 0 && (
        <p className="-mt-2 mb-4 px-0.5 text-xs text-muted">
          Not counted here:{" "}
          {elsewhere
            .map(([code, count]) => `${plural(count, "open deal")} in ${code}`)
            .join(", ")}
          .
        </p>
      )}

      <div className={cn(GRID, WIDE)}>
        <BarChart
          title="Won and lost, last 12 months"
          className=""
          currency={currency}
          granularity="month"
          series={[
            { label: "Won", colour: "in" },
            { label: "Lost", colour: "out" },
          ]}
          buckets={data.bookings.map(({ month, ...amounts }) => ({
            from: month,
            to: monthEnd(month),
            amounts: [amounts.won, amounts.lost],
          }))}
        />
        <Card title="Open pipeline by stage">
          <StageBars
            stages={data.stages}
            currency={currency}
            to={(stage) => deals({ stage })}
          />
        </Card>
      </div>

      <div className={cn(GRID, "lg:grid-cols-2")}>
        <Card title="Follow-ups" description="Late, and in the next 14 days">
          {data.follow_ups.length === 0 ? (
            <p className="text-sm text-muted">Nothing is planned.</p>
          ) : (
            <ul className="flex flex-col gap-3.5">
              {data.follow_ups.map(
                ({ id, name, company, owner, follow_up: next }) =>
                  next && (
                    <li key={id} className="flex items-start gap-3 text-sm">
                      <ActivityIcon type={next.type} />
                      <div className="min-w-0 grow">
                        <p className="break-words text-head">
                          {next.note ?? ACTIVITIES[next.type].label}
                        </p>
                        <p className="text-xs text-muted">
                          {deal(id, name)} · {company.name} · {owner.name}
                        </p>
                      </div>
                      <span className="shrink-0">
                        <DueText date={next.date} />
                      </span>
                    </li>
                  )
              )}
            </ul>
          )}
        </Card>
        <Card title="Latest activity">
          {data.recent_updates.length === 0 ? (
            <p className="text-sm text-muted">Nothing yet.</p>
          ) : (
            <ActivityList
              activities={data.recent_updates}
              about={({ deal_id, deal_name }) => deal(deal_id, deal_name)}
            />
          )}
        </Card>
      </div>

      <div className={cn(GRID, WIDE)}>
        <Reps data={data} to={(ownerId) => deals({ ownerId })} />
        <Card title="Logged in the last 30 days">
          <dl className="grid grid-cols-2 gap-3 text-sm">
            {LOGGED_TYPES.map(({ value, label }) => (
              <div key={value} className="flex items-center gap-3">
                <ActivityIcon type={value} />
                <div>
                  <dt className="text-xs text-muted">{label}s</dt>
                  <dd className="figures font-semibold text-head">
                    {data.activity[value]}
                  </dd>
                </div>
              </div>
            ))}
          </dl>
          {data.lost_by_reason.length > 0 && (
            <>
              <h3 className="mt-5 mb-2">Why deals were lost</h3>
              <ul className="flex flex-col gap-2 text-sm">
                {data.lost_by_reason.map(({ reason, deal_count, value }) => (
                  <li
                    key={reason}
                    className="flex flex-wrap justify-between gap-x-3"
                  >
                    <span>
                      {reason}
                      <span className="figures ms-2 text-xs text-muted">
                        {deal_count}
                      </span>
                    </span>
                    <Money amount={value} currency={currency} />
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      </div>
    </>
  );
}

function Reps({
  data: { reps, currency },
  to,
}: {
  data: DeskDashboard;
  to: (ownerId: string) => string | undefined;
}) {
  return (
    <Card
      title="Sales reps"
      description={`In ${currency}. The quota is the part of the year's for this period.`}
    >
      <DataTable
        label="Sales reps"
        rows={reps}
        rowKey={({ rep }) => rep.id}
        columns={[
          {
            key: "rep",
            header: "Rep",
            cell: ({ rep }) => {
              const address = to(rep.id);
              return address ? (
                <Link to={address} className="hover:text-accent">
                  {rep.name}
                </Link>
              ) : (
                rep.name
              );
            },
          },
          {
            key: "open",
            header: "Open",
            align: "end",
            cell: ({ open }) => open.deal_count,
          },
          {
            key: "weighted",
            header: "Weighted",
            align: "end",
            cell: ({ open }) => <AmountText amount={open.weighted_value} />,
          },
          {
            key: "won",
            header: "Won",
            align: "end",
            cell: ({ won, lost_count }) => (
              <span className="max-md:text-end">
                <AmountText amount={won.value} />
                <span className="block text-xs text-muted">
                  {won.deal_count} won, {lost_count} lost
                </span>
              </span>
            ),
          },
          {
            key: "quota",
            header: "Quota",
            align: "end",
            cell: ({ quota }) =>
              quota === null ? "—" : <AmountText amount={quota} />,
          },
          {
            key: "attainment",
            header: "Reached",
            align: "end",
            cell: ({ attainment }) =>
              attainment === null ? "—" : `${attainment}%`,
          },
        ]}
      />
    </Card>
  );
}
