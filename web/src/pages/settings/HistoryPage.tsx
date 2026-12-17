import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { DateText } from "@/components/ui/Figures";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import type { Schema } from "@/lib/schema";
import { listChanges, type Names } from "@/lib/settings/history";
import { getMembers } from "@/services/members";
import { getSettingsHistory } from "@/services/settings";

export default function HistoryPage() {
  const [pages, setPages] = useState(1);
  // Quotas are kept by person. Without the names the history still reads.
  const members = useResource("organisation/members", getMembers);
  const names = Object.fromEntries(
    (members.data ?? []).map(({ userId, firstName, lastName }) => [
      userId,
      `${firstName} ${lastName}`,
    ])
  );
  return (
    <>
      <PageHeader
        title="History"
        description="Every change to the settings and the people here, newest first"
      />
      <div className="flex flex-col gap-3">
        {Array.from({ length: pages }, (_, index) => (
          <Entries
            key={index}
            page={index + 1}
            names={names}
            onOlder={index + 1 === pages ? () => setPages(pages + 1) : undefined}
          />
        ))}
      </div>
    </>
  );
}

function Entries({
  page,
  names,
  onOlder,
}: {
  page: number;
  names: Names;
  onOlder: (() => void) | undefined;
}) {
  const history = useResource(`settings/history?${page}`, (signal) =>
    getSettingsHistory(page, signal)
  );
  return (
    <ResourceView resource={history}>
      {({ items, hasNext }) => (
        <>
          {page === 1 && items.length === 0 && (
            <div className="rounded-card bg-surface shadow-card">
              <EmptyState title="Nothing has been changed yet" />
            </div>
          )}
          {items.map((entry) => (
            <Entry key={entry.id} entry={entry} names={names} />
          ))}
          {hasNext && onOlder && (
            <Button onClick={onOlder} className="self-center">
              Show older changes
            </Button>
          )}
        </>
      )}
    </ResourceView>
  );
}

function Entry({
  entry,
  names,
}: {
  entry: Schema<"SettingsHistoryEntry">;
  names: Names;
}) {
  return (
    <article className="rounded-card bg-surface px-5 py-4 shadow-card">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2>{entry.sectionTitle}</h2>
        <p className="text-xs text-muted">
          {entry.actor?.name ?? "The system"},{" "}
          <DateText value={entry.createdAt} time />
        </p>
      </div>
      <dl className="mt-2 flex flex-col gap-2 text-sm">
        {listChanges(entry.before, entry.after, names).map((change) => (
          <div key={change.field} className="grid gap-x-4 sm:grid-cols-[180px_minmax(0,1fr)]">
            <dt className="text-muted">{change.label}</dt>
            <dd className="min-w-0 break-words whitespace-pre-line">
              {/* The same on both sides says who or what it was about. */}
              {change.before !== change.after && (
                <>
                  <span className="sr-only">From </span>
                  <span className="text-muted">{change.before}</span>
                  <span aria-hidden className="text-muted"> → </span>
                  <span className="sr-only"> to </span>
                </>
              )}
              <span className="text-head">{change.after}</span>
            </dd>
          </div>
        ))}
      </dl>
      {entry.note && (
        <p className="mt-2.5 border-s-2 border-line-2 ps-3 text-sm break-words">
          <span className="sr-only">Note: </span>
          {entry.note}
        </p>
      )}
    </article>
  );
}
