import { Plus } from "lucide-react";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { PlannedDialog } from "@/components/sales-desk/PlannedDialog";
import { PlannedTable } from "@/components/sales-desk/PlannedTable";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { ListToolbar } from "@/components/ui/ListFilters";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useKept } from "@/hooks/useKept";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { useResource } from "@/hooks/useResource";
import { FUTURE, getFutureSummary, type Planned } from "@/services/future";

export default function FuturePage() {
  const list = useList<Planned>(FUTURE, {
    filters: ["tab", "ownerId", "companyId"],
  });
  const narrowing = list.narrowing(["tab"]);
  const loaded = useResource(
    `${FUTURE}/summary?${JSON.stringify(narrowing)}`,
    (signal) => getFutureSummary(narrowing, signal)
  );
  const summary = useKept(loaded.data, FUTURE);
  const refresh = () => {
    list.reload();
    loaded.reload();
  };
  const adding = useOpenParam(ADD);
  const add = (
    <Button variant="primary" icon={Plus} onClick={() => adding.open("1")}>
      Plan a deal
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Future pipeline"
        description="What to take up later. It counts in no total of the pipeline."
        actions={add}
      />
      <FigureStrip
        label="Planned deals"
        figures={[
          { label: "Planned", value: summary?.all ?? "—" },
          {
            label: "Value a year",
            value: summary ? (
              <MoneyList
                amounts={summary.values.map(({ currency, est_value }) => ({
                  currency,
                  amount: est_value,
                }))}
              />
            ) : (
              "—"
            ),
          },
          {
            label: "To take up now",
            value: summary?.due ?? "—",
            tone: summary?.due ? "bad" : undefined,
          },
          { label: "Within 14 days", value: summary?.due_soon ?? "—" },
        ]}
      />
      <ListToolbar
        list={list}
        searchLabel="Search planned deals"
        tabName="tab"
        tabs={[
          { value: "", label: "All", count: summary?.all },
          { value: "parked", label: "Parked", count: summary?.parked },
          { value: "nurture", label: "Nurture", count: summary?.nurture },
          { value: "moved", label: "Moved", count: summary?.moved },
        ]}
      >
        <OwnerFilter list={list} />
        <PartyFilter party="company" list={list} />
      </ListToolbar>
      <PlannedTable
        list={list}
        onChanged={refresh}
        empty={{
          title: "Nothing is planned here",
          message: "Plan a deal that is not ready yet, or park one that stalls.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {adding.value && (
        <PlannedDialog
          onClose={adding.close}
          onSaved={() => {
            adding.close();
            refresh();
          }}
        />
      )}
    </>
  );
}
