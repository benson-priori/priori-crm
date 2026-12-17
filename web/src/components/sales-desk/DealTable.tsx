import { Hourglass, Star } from "lucide-react";
import type { ReactNode } from "react";

import { DealBadge, DealClose } from "@/components/sales-desk/DealParts";
import { ListTable, type Column } from "@/components/ui/DataTable";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import type { DealActions } from "@/hooks/useDealActions";
import type { List } from "@/hooks/useList";
import { plural } from "@/lib/formats";
import { ACTIVITIES } from "@/lib/sales-desk/activities";
import type { DealRow } from "@/services/deals";

const COMPANY: Column<DealRow> = {
  key: "company",
  header: "Company",
  cell: ({ company }) => company.name,
};

/** Deals with where they stand. */
export function DealTable({
  list,
  actions,
  open,
  ofCompany = false,
  empty,
}: {
  list: List<DealRow>;
  actions: DealActions;
  /** Where a row leads. */
  open: (id: string) => string;
  /** All of one company, so it is not named on each row. */
  ofCompany?: boolean;
  empty: { title: string; message?: string; action?: ReactNode };
}) {
  return (
    <ListTable
      label="Deals"
      list={list}
      rowKey={({ id }) => id}
      rowLink={({ id }) => open(id)}
      flagged={({ close_overdue, follow_up }) =>
        close_overdue || Boolean(follow_up?.overdue)
      }
      columns={[
        {
          key: "name",
          header: "Deal",
          cell: (deal) => (
            <span className="block min-w-0 break-words">
              {deal.name}
              <span className="flex items-center gap-1.5 text-xs font-normal text-muted">
                {deal.deal_number}
                {deal.is_high_value && (
                  <Star
                    size={12}
                    role="img"
                    aria-label="High value"
                    className="text-accent"
                  />
                )}
                {deal.is_stalled && (
                  <Hourglass
                    size={12}
                    role="img"
                    aria-label={`${plural(deal.idle_days, "day")} without activity`}
                    className="text-warn"
                  />
                )}
              </span>
            </span>
          ),
        },
        ...(ofCompany ? [] : [COMPANY]),
        {
          key: "stage",
          header: "Stage",
          cell: (deal) => <DealBadge deal={deal} />,
        },
        {
          key: "value",
          header: "Value a year",
          align: "end",
          cell: ({ value, currency }) => (
            <Money amount={value} currency={currency} />
          ),
        },
        {
          key: "owner",
          header: "Owner",
          cell: ({ owner }) => (
            <span className="whitespace-nowrap">{owner.name}</span>
          ),
        },
        {
          key: "close",
          header: "Close",
          cell: (deal) => (
            <span className="max-md:text-end">
              <DealClose deal={deal} />
            </span>
          ),
        },
        {
          key: "activity",
          header: "Last activity",
          hideOnPhone: true,
          cell: ({ last_activity_on, last_activity_type }) => (
            <>
              <DateText value={last_activity_on} />
              {last_activity_type && (
                <span className="block text-xs text-muted">
                  {ACTIVITIES[last_activity_type].label}
                </span>
              )}
            </>
          ),
        },
      ]}
      actions={(deal) => (
        <ActionMenu
          label={`Actions for ${deal.name}`}
          items={actions.items(deal)}
        />
      )}
      empty={empty}
    />
  );
}
