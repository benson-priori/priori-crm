import { CircleCheck, Maximize2, X } from "lucide-react";
import { useId } from "react";

import { ActivityList } from "@/components/sales-desk/ActivityList";
import {
  DealBadge,
  DealFacts,
  DealFlags,
  NextFollowUp,
  QuickNote,
} from "@/components/sales-desk/DealParts";
import { Button, ButtonLink, IconButton } from "@/components/ui/Button";
import { Money } from "@/components/ui/Figures";
import { Options, Select } from "@/components/ui/Inputs";
import { ActionMenu } from "@/components/ui/Menu";
import { Modal } from "@/components/ui/Modal";
import { ResourceView } from "@/components/ui/States";
import type { DealActions } from "@/hooks/useDealActions";
import type { Resource } from "@/hooks/useResource";
import { STAGE_OPTIONS } from "@/lib/sales-desk/deals";
import { SECTIONS } from "@/lib/sections";
import type { Deal } from "@/services/deals";

/** A deal at the side, with the list still behind it. */
export function DealPanel({
  loaded,
  actions,
  onClose,
  onChanged,
}: {
  loaded: Resource<Deal>;
  actions: DealActions;
  onClose: () => void;
  onChanged: (deal: Deal) => void;
}) {
  const titleId = useId();
  return (
    <Modal
      aria-labelledby={titleId}
      onClose={onClose}
      className="ms-auto me-0 h-dvh max-h-none w-115 max-w-full animate-fade bg-surface text-text shadow-float"
    >
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-between gap-3 px-5 pt-4">
          <span className="figures text-xs text-muted">
            {loaded.data?.deal_number ?? "Deal"}
          </span>
          <span className="flex items-center gap-1">
            {loaded.data && (
              <>
                <ButtonLink
                  size="sm"
                  variant="ghost"
                  icon={Maximize2}
                  to={`${SECTIONS.pipeline.path}/${loaded.data.id}`}
                >
                  Full page
                </ButtonLink>
                <ActionMenu
                  label={`Actions for ${loaded.data.name}`}
                  items={actions.items(loaded.data)}
                />
              </>
            )}
            <IconButton icon={X} size="sm" label="Close" onClick={onClose} />
          </span>
        </div>
        <ResourceView resource={loaded}>
          {(deal) => (
            <PanelBody
              deal={deal}
              titleId={titleId}
              actions={actions}
              onChanged={onChanged}
            />
          )}
        </ResourceView>
      </div>
    </Modal>
  );
}

function PanelBody({
  deal,
  titleId,
  actions,
  onChanged,
}: {
  deal: Deal;
  titleId: string;
  actions: DealActions;
  onChanged: (deal: Deal) => void;
}) {
  const open = deal.status === "open";
  return (
    <>
      <header className="border-b border-line px-5 pt-1 pb-4">
        <h2 id={titleId} className="break-words">
          {deal.name}
        </h2>
        <p className="text-sm text-muted">{deal.company.name}</p>
        <p className="mt-2 font-heading text-xl font-semibold text-head">
          <Money amount={deal.value} currency={deal.currency} />
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {open ? (
            <Select
              aria-label="Stage"
              value={deal.stage}
              disabled={actions.busy === deal.id}
              onChange={(event) => {
                const stage = STAGE_OPTIONS.find(
                  ({ value }) => value === event.target.value
                );
                if (stage) void actions.move(deal, stage.value);
              }}
            >
              <Options options={STAGE_OPTIONS} />
            </Select>
          ) : (
            <DealBadge deal={deal} />
          )}
          <DealFlags deal={deal} />
        </div>
      </header>
      <div className="flex min-h-0 grow flex-col gap-5 overflow-y-auto px-5 py-4">
        {open && (
          <section className="rounded-panel bg-band px-4 py-3.5">
            <h3 className="mb-2">Next follow-up</h3>
            <NextFollowUp deal={deal} actions={actions} />
          </section>
        )}
        <DealFacts deal={deal} />
        {deal.description && (
          <p className="text-sm break-words whitespace-pre-line">
            {deal.description}
          </p>
        )}
        <section className="flex flex-col gap-4">
          <h3>Activity</h3>
          <QuickNote key={deal.id} deal={deal} onSaved={onChanged} />
          <ActivityList activities={deal.activities} />
        </section>
      </div>
      <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3.5">
        {open ? (
          <>
            <Button onClick={() => actions.lose(deal)}>Mark as lost</Button>
            <Button
              variant="primary"
              icon={CircleCheck}
              onClick={() => void actions.win(deal)}
            >
              Mark as won
            </Button>
          </>
        ) : deal.status === "parked" ? (
          <Button onClick={() => void actions.resume(deal)}>
            Bring back to the pipeline
          </Button>
        ) : (
          <Button onClick={() => void actions.reopen(deal)}>Reopen</Button>
        )}
      </footer>
    </>
  );
}
