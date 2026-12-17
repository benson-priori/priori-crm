import { cn } from "@/lib/cn";
import { STAGE_OPTIONS, type Stage } from "@/lib/sales-desk/deals";

/** Where an open deal is on its way. Any other stage can be chosen. */
export function StageSteps({
  stage,
  busy,
  onMove,
}: {
  stage: Stage;
  busy: boolean;
  onMove: (stage: Stage) => void;
}) {
  const at = STAGE_OPTIONS.findIndex(({ value }) => value === stage);
  return (
    <ol
      aria-label="Stage"
      className="mb-4 grid grid-cols-2 gap-1 rounded-card bg-surface p-1.5 shadow-card sm:grid-cols-4"
    >
      {STAGE_OPTIONS.map(({ value, label }, index) => (
        <li key={value}>
          <button
            type="button"
            disabled={busy}
            aria-current={index === at ? "step" : undefined}
            title={index === at ? undefined : `Move to ${label}`}
            onClick={() => {
              if (index !== at) onMove(value);
            }}
            className={cn(
              "w-full rounded-button px-3 py-2 text-sm font-medium transition-colors disabled:cursor-wait",
              index === at
                ? "bg-accent text-white"
                : index < at
                  ? "bg-accent-50 text-accent hover:bg-accent-100"
                  : "text-muted hover:bg-hover hover:text-head"
            )}
          >
            {label}
          </button>
        </li>
      ))}
    </ol>
  );
}
