import { useSearchParams } from "react-router-dom";

import { DataTable } from "@/components/ui/DataTable";
import { DateText } from "@/components/ui/Figures";
import { Options, Select } from "@/components/ui/Inputs";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useFilters } from "@/hooks/useFilters";
import { useResource } from "@/hooks/useResource";
import { describeEvent } from "@/lib/platform";
import {
  getPlatformHistory,
  getPlatformOrganisations,
} from "@/services/platform";

const PER_PAGE = 25;

export default function HistoryPage() {
  const { filter, setFilters } = useFilters();
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Math.trunc(Number(params.get("page"))) || 1);
  const organisationId = filter("organisation");
  const organisations = useResource("platform/owners", getPlatformOrganisations);
  const history = useResource(
    `platform/audit?${organisationId ?? ""}&${page}`,
    (signal) =>
      getPlatformHistory({ organisationId, page, perPage: PER_PAGE }, signal)
  );

  return (
    <>
      <PageHeader
        title="History"
        description="What was done in every organisation, newest first, without what is in their records"
        actions={
          <Select
            aria-label="Organisation"
            className="md:w-65"
            value={organisationId ?? ""}
            onChange={(event) =>
              setFilters({ organisation: event.target.value })
            }
          >
            <option value="">Every organisation</option>
            <Options
              options={(organisations.data ?? []).map(({ id, fullName }) => ({
                value: id,
                label: fullName,
              }))}
            />
          </Select>
        }
      />
      <ResourceView resource={history}>
        {({ entries, total }) => (
          <>
            {entries.length === 0 ? (
              <div className="rounded-card bg-surface shadow-card">
                <EmptyState title="Nothing here yet" />
              </div>
            ) : (
              <DataTable
                label="History"
                rows={entries}
                rowKey={({ id }) => id}
                columns={[
                  {
                    key: "what",
                    header: "What",
                    cell: (entry) => {
                      const { what, detail } = describeEvent(entry);
                      return (
                        <span className="min-w-0 break-words">
                          {what}
                          <span className="block text-xs font-normal text-muted">
                            {detail}
                          </span>
                        </span>
                      );
                    },
                  },
                  {
                    key: "organisation",
                    header: "Organisation",
                    cell: ({ organisation }) => organisation?.name ?? "—",
                  },
                  {
                    key: "who",
                    header: "Who",
                    cell: ({ actor }) =>
                      actor ? actor.name || actor.email : "The system",
                  },
                  {
                    key: "when",
                    header: "When",
                    cell: ({ createdAt }) => <DateText value={createdAt} time />,
                  },
                ]}
              />
            )}
            <Pagination
              metadata={{
                page,
                per_page: PER_PAGE,
                total,
                total_pages: Math.ceil(total / PER_PAGE),
                has_prev: page > 1,
                has_next: page * PER_PAGE < total,
              }}
              onPage={(next) =>
                setParams((previous) => {
                  const changed = new URLSearchParams(previous);
                  changed.set("page", String(next));
                  return changed;
                })
              }
            />
          </>
        )}
      </ResourceView>
    </>
  );
}
