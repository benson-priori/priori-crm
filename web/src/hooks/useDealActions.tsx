import {
  CalendarClock,
  CircleCheck,
  CircleX,
  Clock,
  MessageSquarePlus,
  Pencil,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { ActivityDialog } from "@/components/sales-desk/ActivityDialog";
import { DealDialog } from "@/components/sales-desk/DealDialog";
import {
  FollowUpDialog,
  LostDialog,
  ParkDialog,
} from "@/components/sales-desk/DealDialogs";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { formatMoney } from "@/lib/formats";
import { STAGE_OPTIONS, type Stage } from "@/lib/sales-desk/deals";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  clearFollowUp,
  closeDeal,
  deleteDeal,
  getDeal,
  moveDeal,
  reopenDeal,
  resumeDeal,
  type Deal,
  type DealRow,
} from "@/services/deals";

type Open =
  | { what: "edit"; deal: Deal }
  | {
      what: "activity" | "complete" | "follow-up" | "lost" | "park";
      deal: DealRow;
    };

export type DealActions = ReturnType<typeof useDealActions>;

/**
 * Everything that can be done to a deal, for its row, the panel beside the
 * list and its own page. Render `dialogs` once on the page.
 */
export function useDealActions({
  onChanged,
  onDeleted = () => onChanged(),
}: {
  /** Gets the deal as it is now. */
  onChanged: (deal?: Deal) => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  /** Deleting is for good, so the API leaves it to managers and admins. */
  const canDelete = can({ role: "manager" });
  const confirm = useConfirm();
  const { busy, act } = useAction();
  const [open, setOpen] = useState<Open>();

  const run = async (
    { id }: DealRow,
    action: () => Promise<Deal>,
    done: string
  ) => {
    const saved = await act(id, action, done);
    if (saved) onChanged(saved.answer);
  };

  /** A row does not have its description, nor says what is fixed. */
  const edit = async ({ id }: DealRow) => {
    const found = await act(id, () => getDeal(id), "");
    if (found) setOpen({ what: "edit", deal: found.answer });
  };

  const move = (deal: DealRow, stage: Stage) =>
    run(
      deal,
      () => moveDeal(deal.id, stage),
      `${deal.name} is at ${STAGE_OPTIONS.find(({ value }) => value === stage)?.label ?? stage}.`
    );

  const win = async (deal: DealRow) => {
    const yes = await confirm({
      title: `Mark ${deal.name} as won?`,
      body: `It counts ${formatMoney(deal.value, deal.currency)} as won today for ${deal.company.name}, and their onboarding starts unless one is under way.`,
      confirmLabel: "Mark as won",
    });
    if (yes) {
      await run(
        deal,
        () => closeDeal(deal.id, { result: "won" }),
        `${deal.name} is won.`
      );
    }
  };

  const reopen = async (deal: DealRow) => {
    const yes = await confirm({
      title: `Reopen ${deal.name}?`,
      body: `It goes back to negotiation and into the pipeline.${deal.status === "won" ? " The onboarding it started stays." : ""}`,
      confirmLabel: "Reopen",
    });
    if (yes) {
      await run(deal, () => reopenDeal(deal.id), `${deal.name} is open again.`);
    }
  };

  const resume = (deal: DealRow) =>
    run(deal, () => resumeDeal(deal.id), `${deal.name} is in the pipeline.`);

  const clear = (deal: DealRow) =>
    run(deal, () => clearFollowUp(deal.id), "The follow-up is removed.");

  const remove = async (deal: DealRow) => {
    const yes = await confirm({
      title: `Delete ${deal.name}?`,
      body: "The deal, its activity and its draft quotes are deleted for good.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      deal.id,
      () => deleteDeal(deal.id),
      `${deal.deal_number} is deleted.`
    );
    if (done) onDeleted();
  };

  const items = (deal: DealRow): MenuItems => {
    const isOpen = deal.status === "open";
    const closed = deal.status === "won" || deal.status === "lost";
    return [
      { label: "Edit", icon: Pencil, onSelect: () => void edit(deal) },
      {
        label: "Log activity",
        icon: MessageSquarePlus,
        onSelect: () => setOpen({ what: "activity", deal }),
      },
      isOpen && {
        label: deal.follow_up ? "Change the follow-up" : "Plan a follow-up",
        icon: CalendarClock,
        onSelect: () => setOpen({ what: "follow-up", deal }),
      },
      isOpen && { separator: true },
      isOpen && { heading: "Stage" },
      ...(isOpen
        ? STAGE_OPTIONS.map(({ value, label }) => ({
            label,
            checked: value === deal.stage,
            onSelect: () => {
              if (value !== deal.stage) void move(deal, value);
            },
          }))
        : []),
      { separator: true },
      isOpen && {
        label: "Mark as won",
        icon: CircleCheck,
        onSelect: () => void win(deal),
      },
      isOpen && {
        label: "Mark as lost",
        icon: CircleX,
        onSelect: () => setOpen({ what: "lost", deal }),
      },
      isOpen &&
        can(SECTIONS.future) && {
          label: "Move to the future pipeline",
          icon: Clock,
          onSelect: () => setOpen({ what: "park", deal }),
        },
      closed && {
        label: "Reopen",
        icon: RotateCcw,
        onSelect: () => void reopen(deal),
      },
      deal.status === "parked" && {
        label: "Bring back to the pipeline",
        icon: RotateCcw,
        onSelect: () => void resume(deal),
      },
      // One that is won or lost is part of the history.
      !closed && canDelete && { separator: true },
      !closed &&
        canDelete && {
          label: "Delete",
          icon: Trash2,
          danger: true,
          onSelect: () => void remove(deal),
        },
    ];
  };

  const close = () => setOpen(undefined);
  const saved = (deal: Deal) => {
    close();
    onChanged(deal);
  };
  let dialogs: ReactNode = null;
  if (open) {
    const props = { onClose: close, onSaved: saved };
    if (open.what === "edit") {
      dialogs = <DealDialog {...props} deal={open.deal} />;
    } else if (open.what === "follow-up") {
      dialogs = <FollowUpDialog {...props} deal={open.deal} />;
    } else if (open.what === "lost") {
      dialogs = <LostDialog {...props} deal={open.deal} />;
    } else if (open.what === "park") {
      dialogs = <ParkDialog {...props} deal={open.deal} />;
    } else {
      dialogs = (
        <ActivityDialog
          {...props}
          deal={open.deal}
          completing={open.what === "complete"}
        />
      );
    }
  }

  return {
    busy,
    items,
    dialogs,
    edit,
    move,
    win,
    reopen,
    resume,
    clear,
    log: (deal: DealRow) => setOpen({ what: "activity", deal }),
    complete: (deal: DealRow) => setOpen({ what: "complete", deal }),
    plan: (deal: DealRow) => setOpen({ what: "follow-up", deal }),
    lose: (deal: DealRow) => setOpen({ what: "lost", deal }),
  };
}
