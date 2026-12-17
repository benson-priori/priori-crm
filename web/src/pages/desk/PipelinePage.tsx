import { FileDown, Plus } from "lucide-react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { DealDialog } from "@/components/sales-desk/DealDialog";
import { DealPanel } from "@/components/sales-desk/DealPanel";
import { DealTable } from "@/components/sales-desk/DealTable";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { Button } from "@/components/ui/Button";
import { CurrencySwitch } from "@/components/ui/CurrencySwitch";
import { FigureStrip } from "@/components/ui/Facts";
import { Money } from "@/components/ui/Figures";
import { FilterSelect, ListToolbar } from "@/components/ui/ListFilters";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useAction } from "@/hooks/useAction";
import { useDealActions } from "@/hooks/useDealActions";
import { useKept } from "@/hooks/useKept";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { useResource } from "@/hooks/useResource";
import { pageAt } from "@/lib/query";
import { CLOSE_WINDOWS, FOCUSES, STAGE_OPTIONS } from "@/lib/sales-desk/deals";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { getDeal, getPipelineSummary, type DealRow } from "@/services/deals";
import { downloadFile } from "@/services/files";

const PATH = SECTIONS.pipeline.path;

export default function PipelinePage() {
  const { context } = useOrganisation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  // One currency at a time: their values are never added together.
  const currency = params.get("currency") ?? context.reportingCurrency;
  const list = useList<DealRow>("deals", {
    filters: ["ownerId", "companyId", "stage", "close", "focus"],
    // Open ones first. The tabs have every other answer.
    fixed: { currency, tab: params.get("tab") ?? "open" },
  });
  const narrowing = { ...list.narrowing(), tab: undefined };
  const loaded = useResource(
    `deals/summary?${JSON.stringify(narrowing)}`,
    (signal) => getPipelineSummary(narrowing, signal)
  );
  const summary = useKept(loaded.data, currency);

  const adding = useOpenParam(ADD);
  const viewing = useOpenParam("deal");
  const viewed = useResource(
    viewing.value ? `deals/${viewing.value}` : null,
    (signal) => getDeal(viewing.value ?? "", signal)
  );
  const refresh = () => {
    list.reload();
    loaded.reload();
  };
  const actions = useDealActions({
    onChanged: (deal) => {
      if (deal && deal.id === viewing.value) viewed.setData(deal);
      refresh();
    },
    onDeleted: () => {
      if (viewing.value) viewing.close();
      refresh();
    },
  });
  const exporting = useAction();
  const add = (
    <Button variant="primary" icon={Plus} onClick={() => adding.open("1")}>
      Add deal
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Pipeline"
        description="What you are selling, and what it is worth a year"
        actions={
          <>
            <Button
              icon={FileDown}
              pending={Boolean(exporting.busy)}
              onClick={() =>
                void exporting.act(
                  "csv",
                  () =>
                    downloadFile(
                      {
                        path: "sales-desk/exports/pipeline",
                        query: list.narrowing(),
                      },
                      "Pipeline.csv"
                    ),
                  ""
                )
              }
            >
              Export
            </Button>
            {add}
          </>
        }
      />
      <div className="mb-3 empty:hidden">
        <CurrencySwitch
          value={currency}
          onChange={(code) => list.setFilters({ currency: code })}
        />
      </div>
      <FigureStrip
        label={`Open deals in ${currency}`}
        figures={[
          { label: "Open deals", value: summary?.open ?? "—" },
          {
            label: "Pipeline",
            value: summary ? (
              <Money amount={summary.open_value} currency={currency} />
            ) : (
              "—"
            ),
          },
          {
            label: "Weighted",
            value: summary ? (
              <Money amount={summary.weighted_value} currency={currency} />
            ) : (
              "—"
            ),
            note: "By the chance of winning each",
          },
          {
            label: "Need attention",
            value: summary?.attention.attention ?? "—",
            tone: summary?.attention.attention ? "bad" : undefined,
            to: pageAt(PATH, { currency, focus: "attention" }),
          },
        ]}
      />
      <ListToolbar
        list={list}
        searchLabel="Search deals"
        tabName="tab"
        tabs={[
          { value: "", label: "Open", count: summary?.open },
          { value: "won", label: "Won", count: summary?.won },
          { value: "lost", label: "Lost", count: summary?.lost },
          { value: "all", label: "All", count: summary?.all },
        ]}
      >
        <OwnerFilter list={list} />
        <FilterSelect
          list={list}
          name="stage"
          label="Stage"
          all="Every stage"
          options={STAGE_OPTIONS}
        />
        <FilterSelect
          list={list}
          name="close"
          label="Expected close"
          all="Any close date"
          options={CLOSE_WINDOWS}
        />
        <FilterSelect
          list={list}
          name="focus"
          label="Show"
          all="Every deal"
          options={FOCUSES}
        />
        <PartyFilter party="company" list={list} />
      </ListToolbar>
      <DealTable
        list={list}
        actions={actions}
        open={viewing.address}
        empty={{
          title: `No deals here in ${currency}`,
          message: "Add what you are selling, and follow it until it is won.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />

      {viewing.value && (
        <DealPanel
          loaded={viewed}
          actions={actions}
          onClose={viewing.close}
          onChanged={(deal) => {
            viewed.setData(deal);
            refresh();
          }}
        />
      )}
      {actions.dialogs}
      {adding.value && (
        <DealDialog
          onClose={adding.close}
          onSaved={({ id }) =>
            void navigate(`${PATH}/${id}`, { replace: true })
          }
        />
      )}
    </>
  );
}
