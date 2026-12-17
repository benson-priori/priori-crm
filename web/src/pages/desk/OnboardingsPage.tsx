import { Plus } from "lucide-react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { StartOnboardingDialog } from "@/components/sales-desk/OnboardingDialogs";
import { OnboardingTable } from "@/components/sales-desk/OnboardingTable";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { Button } from "@/components/ui/Button";
import { FigureStrip } from "@/components/ui/Facts";
import { ListToolbar } from "@/components/ui/ListFilters";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useKept } from "@/hooks/useKept";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import {
  getOnboardingSummary,
  ONBOARDINGS,
  type Onboarding,
} from "@/services/onboarding";

export default function OnboardingsPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const list = useList<Onboarding>(ONBOARDINGS, {
    filters: ["ownerId", "companyId"],
    fixed: { tab: params.get("tab") ?? "active" },
  });
  const narrowing = { ...list.narrowing(), tab: undefined };
  const loaded = useResource(
    `${ONBOARDINGS}/summary?${JSON.stringify(narrowing)}`,
    (signal) => getOnboardingSummary(narrowing, signal)
  );
  const summary = useKept(loaded.data, ONBOARDINGS);
  const adding = useOpenParam(ADD);
  const add = (
    <Button variant="primary" icon={Plus} onClick={() => adding.open("1")}>
      Start onboarding
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Onboarding"
        description="Getting new customers going. Winning a deal starts one."
        actions={add}
      />
      <FigureStrip
        label="Onboardings under way"
        figures={[
          { label: "Under way", value: summary?.active ?? "—" },
          { label: "Open tasks", value: summary?.open_tasks ?? "—" },
          {
            label: "Tasks waiting on the customer",
            value: summary?.waiting_tasks ?? "—",
          },
          {
            label: "Past go-live",
            value: summary?.late ?? "—",
            tone: summary?.late ? "bad" : undefined,
          },
        ]}
      />
      <ListToolbar
        list={list}
        searchLabel="Search onboardings"
        tabName="tab"
        tabs={[
          { value: "", label: "Under way", count: summary?.active },
          { value: "waiting", label: "Waiting", count: summary?.waiting },
          { value: "done", label: "Completed", count: summary?.done },
          { value: "all", label: "All", count: summary?.all },
        ]}
      >
        <OwnerFilter list={list} />
        <PartyFilter party="company" list={list} />
      </ListToolbar>
      <OnboardingTable
        list={list}
        empty={{
          title: "No onboardings here",
          message: "One starts when a deal is won, or you can start it here.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {adding.value && (
        <StartOnboardingDialog
          onClose={adding.close}
          onSaved={({ id }) =>
            void navigate(`${SECTIONS.onboarding.path}/${id}`, {
              replace: true,
            })
          }
        />
      )}
    </>
  );
}
