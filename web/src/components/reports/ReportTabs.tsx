import { Tabs } from "@/components/ui/Tabs";
import type { useReportChoice } from "@/hooks/useReportChoice";
import { pageAt } from "@/lib/query";
import type { Section } from "@/lib/sections";

/** A report and the ageing of the same side, in the same currency. */
export function ReportTabs({
  section,
  party,
  state: { carried, filter },
}: {
  section: Section;
  party: "customerId" | "vendorId";
  state: Pick<ReturnType<typeof useReportChoice>, "carried" | "filter">;
}) {
  const query = { ...carried, [party]: filter(party) };
  return (
    <div className="mb-4">
      <Tabs
        label={section.label}
        tabs={[
          { to: pageAt(section.path, query), label: "Report", end: true },
          { to: pageAt(`${section.path}/ageing`, query), label: "Ageing" },
        ]}
      />
    </div>
  );
}
