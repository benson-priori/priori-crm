import { CircleCheck, MessageSquarePlus, RotateCcw } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";

import { ActivityList } from "@/components/sales-desk/ActivityList";
import { DealOnboarding } from "@/components/sales-desk/DealOnboarding";
import {
  DealBadge,
  DealFacts,
  DealFlags,
  NextFollowUp,
  QuickNote,
} from "@/components/sales-desk/DealParts";
import { DealQuotes } from "@/components/sales-desk/DealQuotes";
import { StageSteps } from "@/components/sales-desk/StageSteps";
import { Button } from "@/components/ui/Button";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useDealActions } from "@/hooks/useDealActions";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { getDeal, type Deal } from "@/services/deals";

export default function DealPage() {
  const { id = "" } = useParams();
  const loaded = useResource(`deals/${id}`, (signal) => getDeal(id, signal));
  return (
    <ResourceView resource={loaded}>
      {(deal) => <DealRecord deal={deal} onChanged={loaded.setData} />}
    </ResourceView>
  );
}

function DealRecord({
  deal,
  onChanged,
}: {
  deal: Deal;
  onChanged: (deal: Deal) => void;
}) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const actions = useDealActions({
    onChanged: (saved) => {
      if (saved) onChanged(saved);
    },
    onDeleted: () => void navigate(SECTIONS.pipeline.path, { replace: true }),
  });
  const open = deal.status === "open";

  return (
    <>
      <PageHeader
        title={deal.name}
        badge={
          <>
            <DealBadge deal={deal} />
            <DealFlags deal={deal} />
          </>
        }
        description={`${deal.company.name} · ${deal.deal_number}`}
        actions={
          <>
            {open ? (
              <>
                <Button
                  icon={MessageSquarePlus}
                  onClick={() => actions.log(deal)}
                >
                  Log activity
                </Button>
                <Button
                  variant="primary"
                  icon={CircleCheck}
                  onClick={() => void actions.win(deal)}
                >
                  Mark as won
                </Button>
              </>
            ) : (
              <Button
                icon={RotateCcw}
                onClick={() =>
                  void (deal.status === "parked"
                    ? actions.resume(deal)
                    : actions.reopen(deal))
                }
              >
                {deal.status === "parked"
                  ? "Bring back to the pipeline"
                  : "Reopen"}
              </Button>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${deal.name}`}
              items={actions.items(deal)}
            />
          </>
        }
      />
      {open && (
        <StageSteps
          stage={deal.stage}
          busy={actions.busy === deal.id}
          onMove={(stage) => void actions.move(deal, stage)}
        />
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="flex min-w-0 flex-col gap-4">
          {deal.description && (
            <Card title="Description">
              <p className="text-sm break-words whitespace-pre-line">
                {deal.description}
              </p>
            </Card>
          )}
          {can(SECTIONS.deskQuotes) && <DealQuotes deal={deal} />}
          <Card title="Activity">
            <div className="flex flex-col gap-5">
              <QuickNote deal={deal} onSaved={onChanged} />
              <ActivityList activities={deal.activities} />
            </div>
          </Card>
        </div>
        <div className="flex min-w-0 flex-col gap-4 max-lg:order-first">
          {open && (
            <Card title="Next follow-up">
              <NextFollowUp deal={deal} actions={actions} />
            </Card>
          )}
          {deal.status === "won" && can(SECTIONS.onboarding) && (
            <DealOnboarding deal={deal} />
          )}
          <Card title="Details">
            <DealFacts deal={deal} />
          </Card>
        </div>
      </div>
      {actions.dialogs}
    </>
  );
}
