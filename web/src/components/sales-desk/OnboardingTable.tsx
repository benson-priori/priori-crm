import type { ReactNode } from "react";

import { StatusBadge } from "@/components/ui/Badge";
import { ListTable, type Column } from "@/components/ui/DataTable";
import { DateText, DueText } from "@/components/ui/Figures";
import { Progress } from "@/components/ui/Progress";
import type { List } from "@/hooks/useList";
import { plural } from "@/lib/formats";
import { SECTIONS } from "@/lib/sections";
import type { Onboarding } from "@/services/onboarding";

const COMPANY: Column<Onboarding> = {
  key: "company",
  header: "Company",
  cell: ({ company, deal }) => (
    <span className="block min-w-0 break-words">
      {company.name}
      {deal && (
        <span className="block text-xs font-normal text-muted">
          {deal.name}
        </span>
      )}
    </span>
  ),
};

/** All of one company: the deal says which is which. */
const DEAL: Column<Onboarding> = {
  key: "deal",
  header: "For",
  cell: ({ deal }) => deal?.name ?? "The company",
};

export function OnboardingTable({
  list,
  ofCompany = false,
  empty,
}: {
  list: List<Onboarding>;
  ofCompany?: boolean;
  empty: { title: string; message?: string; action?: ReactNode };
}) {
  return (
    <ListTable
      label="Onboardings"
      list={list}
      rowKey={({ id }) => id}
      rowLink={({ id }) => `${SECTIONS.onboarding.path}/${id}`}
      flagged={({ is_late }) => is_late}
      columns={[
        ofCompany ? DEAL : COMPANY,
        {
          key: "progress",
          header: "Tasks",
          cell: ({ percent_done, tasks_done, tasks_total, tasks_waiting }) => (
            <span className="block">
              <Progress
                percent={percent_done}
                label={`${tasks_done} of ${tasks_total}`}
              />
              {tasks_waiting > 0 && (
                <span className="text-xs text-warn">
                  {plural(tasks_waiting, "task")} waiting on them
                </span>
              )}
            </span>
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
          key: "target",
          header: "Go-live",
          cell: ({ target_on, status }) => (
            <span className="max-md:text-end">
              <DateText value={target_on} />
              {target_on && status !== "done" && (
                <span className="block">
                  <DueText date={target_on} />
                </span>
              )}
            </span>
          ),
        },
        {
          key: "status",
          header: "Status",
          cell: ({ status }) => (
            <StatusBadge kind="onboarding" status={status} />
          ),
        },
      ]}
      empty={empty}
    />
  );
}
