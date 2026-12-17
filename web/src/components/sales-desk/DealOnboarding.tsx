import { Link } from "react-router-dom";

import { StatusBadge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Page";
import { Progress } from "@/components/ui/Progress";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import type { DealRow } from "@/services/deals";
import { getOnboardingOfDeal } from "@/services/onboarding";

/** How far the onboarding of a won deal is. Nothing when it has none. */
export function DealOnboarding({ deal }: { deal: DealRow }) {
  const loaded = useResource(`onboardings?deal=${deal.id}`, (signal) =>
    getOnboardingOfDeal(deal, signal)
  );
  const onboarding = loaded.data;
  if (!onboarding) return null;
  return (
    <Card
      title="Onboarding"
      actions={<StatusBadge kind="onboarding" status={onboarding.status} />}
    >
      <div className="flex flex-col gap-3 text-sm">
        <Progress
          percent={onboarding.percent_done}
          label={`${onboarding.tasks_done} of ${onboarding.tasks_total}`}
        />
        <Link
          to={`${SECTIONS.onboarding.path}/${onboarding.id}`}
          className="text-accent hover:underline"
        >
          Open the checklist
        </Link>
      </div>
    </Card>
  );
}
