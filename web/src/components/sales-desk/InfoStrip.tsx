import type { ReactNode } from "react";

/** A record's details side by side, in a row that wraps. */
export function InfoStrip({
  label,
  facts,
}: {
  label: string;
  facts: readonly { label: string; value: ReactNode }[];
}) {
  return (
    <dl
      aria-label={label}
      className="mb-4 grid grid-cols-2 gap-x-5 gap-y-3 rounded-card bg-surface px-4.5 py-3.5 text-sm shadow-card lg:flex lg:flex-wrap lg:justify-between"
    >
      {facts.map((fact) => (
        <div key={fact.label} className="min-w-0">
          <dt className="text-xs text-muted">{fact.label}</dt>
          <dd className="mt-0.5 break-words text-head">{fact.value || "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
