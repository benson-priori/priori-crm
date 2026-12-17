import { ArrowRight, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { PlannedDialog } from "@/components/sales-desk/PlannedDialog";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ListTable, type Column } from "@/components/ui/DataTable";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu, type MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import type { List } from "@/hooks/useList";
import { PLANNED_TYPES } from "@/lib/sales-desk/planned-form";
import { SECTIONS } from "@/lib/sections";
import { optionLabel } from "@/lib/settings/options";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { deletePlanned, movePlanned, type Planned } from "@/services/future";

const COMPANY: Column<Planned> = {
  key: "company",
  header: "Company",
  cell: ({ company }) => company.name,
};

const dealPage = (id: string) => `${SECTIONS.pipeline.path}/${id}`;

/** Planned deals, with what can be done to each. */
export function PlannedTable({
  list,
  ofCompany = false,
  onChanged,
  empty,
}: {
  list: List<Planned>;
  ofCompany?: boolean;
  onChanged: () => void;
  empty: { title: string; message?: string; action?: ReactNode };
}) {
  const { can } = useOrganisation();
  const pipeline = can(SECTIONS.pipeline);
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act } = useAction();
  const [editing, setEditing] = useState<Planned>();

  const move = async ({ id, title }: Planned) => {
    const done = await act(
      id,
      () => movePlanned(id),
      `${title} is in the pipeline.`
    );
    if (done) void navigate(dealPage(done.answer.id));
  };

  const remove = async ({ id, title }: Planned) => {
    const yes = await confirm({
      title: `Delete ${title}?`,
      body: "It is removed from the future pipeline for good.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(id, () => deletePlanned(id), `${title} is deleted.`);
    if (done) onChanged();
  };

  const items = (planned: Planned): MenuItems => [
    planned.deal &&
      pipeline && {
        label: "Open the deal",
        icon: ExternalLink,
        to: dealPage(planned.deal.id),
      },
    !planned.is_moved && {
      label: "Edit",
      icon: Pencil,
      onSelect: () => setEditing(planned),
    },
    // A parked deal is deleted from its own page.
    !planned.is_moved &&
      !planned.deal && {
        label: "Delete",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(planned),
      },
  ];

  return (
    <>
      <ListTable
        label="Planned deals"
        list={list}
        rowKey={({ id }) => id}
        flagged={({ due, is_moved }) => !is_moved && due.state === "overdue"}
        columns={[
          {
            key: "title",
            header: "Planned deal",
            cell: ({ title, type, deal, why }) => (
              <span className="block min-w-0 break-words">
                {title}
                <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs font-normal text-muted">
                  <Badge tone={type === "parked" ? "warn" : "info"}>
                    {optionLabel(PLANNED_TYPES, type)}
                  </Badge>
                  {deal?.deal_number}
                </span>
                {why && (
                  <span className="mt-1 block max-w-90 text-xs font-normal whitespace-pre-line text-muted">
                    {why}
                  </span>
                )}
              </span>
            ),
          },
          ...(ofCompany ? [] : [COMPANY]),
          {
            key: "engage",
            header: "Take up on",
            cell: ({ engage_on, is_moved, moved_at }) => (
              <span className="max-md:text-end">
                <DateText value={engage_on} />
                <span className="block">
                  {is_moved ? (
                    <span className="text-xs text-muted">
                      Moved <DateText value={moved_at} />
                    </span>
                  ) : (
                    <DueText date={engage_on} />
                  )}
                </span>
              </span>
            ),
          },
          {
            key: "value",
            header: "Value a year",
            align: "end",
            cell: ({ est_value, currency }) =>
              est_value === null ? (
                "—"
              ) : (
                <Money amount={est_value} currency={currency} />
              ),
          },
          {
            key: "next",
            header: "Next step",
            cell: ({ next_step }) => (
              <span className="min-w-0 break-words max-md:text-end">
                {next_step ?? "—"}
              </span>
            ),
          },
          {
            key: "owner",
            header: "Owner",
            cell: ({ owner }) => (
              <span className="whitespace-nowrap">{owner?.name ?? "—"}</span>
            ),
          },
          {
            key: "move",
            header: "Pipeline",
            cell: (planned) =>
              planned.is_moved ? (
                <Badge tone="ok">Moved</Badge>
              ) : (
                pipeline && (
                  <Button
                    size="sm"
                    icon={ArrowRight}
                    pending={busy === planned.id}
                    onClick={() => void move(planned)}
                  >
                    Move
                  </Button>
                )
              ),
          },
        ]}
        actions={(planned) => (
          <ActionMenu
            label={`Actions for ${planned.title}`}
            items={items(planned)}
          />
        )}
        empty={empty}
      />
      {editing && (
        <PlannedDialog
          planned={editing}
          onClose={() => setEditing(undefined)}
          onSaved={() => {
            setEditing(undefined);
            onChanged();
          }}
        />
      )}
    </>
  );
}
