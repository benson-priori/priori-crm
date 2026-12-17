import { CircleCheck, Pencil, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Checklist } from "@/components/sales-desk/Checklist";
import { EditOnboardingDialog } from "@/components/sales-desk/OnboardingDialogs";
import { StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Facts } from "@/components/ui/Facts";
import { DateText, DueText } from "@/components/ui/Figures";
import { Card, PageHeader } from "@/components/ui/Page";
import { Progress } from "@/components/ui/Progress";
import { ResourceView } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { usePageLink } from "@/hooks/usePageLink";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import {
  completeOnboarding,
  getOnboarding,
  reopenOnboarding,
  type Onboarding,
} from "@/services/onboarding";

export default function OnboardingPage() {
  const { id = "" } = useParams();
  const loaded = useResource(`onboardings/${id}`, (signal) =>
    getOnboarding(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(onboarding) => (
        <OnboardingRecord onboarding={onboarding} onChanged={loaded.setData} />
      )}
    </ResourceView>
  );
}

function OnboardingRecord({
  onboarding,
  onChanged,
}: {
  onboarding: Onboarding;
  onChanged: (onboarding: Onboarding) => void;
}) {
  const link = usePageLink();
  const { busy, act } = useAction();
  const [editing, setEditing] = useState(false);
  const { id, company, deal, status, target_on } = onboarding;
  const done = status === "done";
  const companyPage = link(SECTIONS.companies, undefined, `/${company.id}`);
  const dealPage =
    deal && link(SECTIONS.pipeline, undefined, `/${deal.id}`);

  const run = async (action: () => Promise<Onboarding>, text: string) => {
    const saved = await act(id, action, text);
    if (saved) onChanged(saved.answer);
  };

  return (
    <>
      <PageHeader
        title={company.name}
        badge={<StatusBadge kind="onboarding" status={status} />}
        description={deal ? `Onboarding for ${deal.name}` : "Onboarding"}
        actions={
          <>
            <Button icon={Pencil} onClick={() => setEditing(true)}>
              Edit
            </Button>
            {done ? (
              <Button
                icon={RotateCcw}
                pending={Boolean(busy)}
                onClick={() =>
                  void run(
                    () => reopenOnboarding(id),
                    "The onboarding is open again."
                  )
                }
              >
                Reopen
              </Button>
            ) : (
              <Button
                variant="primary"
                icon={CircleCheck}
                disabled={!onboarding.can_complete}
                title={
                  onboarding.can_complete
                    ? undefined
                    : "Tick off every task first"
                }
                pending={Boolean(busy)}
                onClick={() =>
                  void run(
                    () => completeOnboarding(id),
                    `The onboarding of ${company.name} is completed.`
                  )
                }
              >
                Complete
              </Button>
            )}
          </>
        }
      />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <Card
          title="Checklist"
          actions={
            <Progress
              percent={onboarding.percent_done}
              label={`${onboarding.tasks_done} of ${onboarding.tasks_total}`}
              className="w-40"
            />
          }
        >
          <Checklist onboarding={onboarding} onChanged={onChanged} />
        </Card>
        <div className="flex min-w-0 flex-col gap-4 max-lg:order-first">
          <Card title="Details">
            <Facts
              facts={[
                {
                  label: "Company",
                  value: companyPage ? (
                    <Link
                      to={companyPage}
                      className="text-accent hover:underline"
                    >
                      {company.name}
                    </Link>
                  ) : (
                    company.name
                  ),
                },
                { label: "Contact", value: company.contact },
                {
                  label: "Deal",
                  value: dealPage ? (
                    <Link to={dealPage} className="text-accent hover:underline">
                      {deal.deal_number}
                    </Link>
                  ) : (
                    deal?.deal_number
                  ),
                },
                { label: "Owner", value: onboarding.owner.name },
                {
                  label: "Start",
                  value: <DateText value={onboarding.start_on} />,
                },
                {
                  label: "Go-live",
                  value: target_on && (
                    <>
                      <DateText value={target_on} />
                      {!done && (
                        <span className="block">
                          <DueText date={target_on} />
                        </span>
                      )}
                    </>
                  ),
                },
                {
                  label: "Completed",
                  value: onboarding.completed_at && (
                    <DateText value={onboarding.completed_at} />
                  ),
                },
              ]}
            />
          </Card>
          {onboarding.notes && (
            <Card title="Notes">
              <p className="text-sm break-words whitespace-pre-line">
                {onboarding.notes}
              </p>
            </Card>
          )}
        </div>
      </div>
      {editing && (
        <EditOnboardingDialog
          onboarding={onboarding}
          onClose={() => setEditing(false)}
          onSaved={(saved) => {
            setEditing(false);
            onChanged(saved);
          }}
        />
      )}
    </>
  );
}
