import { useEffect, useRef } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/formats";

/**
 * The parts of a record. Each tab has its own address, so it can be linked
 * to and Back works; that makes them links, not ARIA tabs. On a phone the row
 * scrolls, and the open tab is brought into view.
 */
export function Tabs({
  label,
  tabs,
}: {
  label: string;
  tabs: readonly { to: string; label: string; count?: number; end?: boolean }[];
}) {
  const row = useRef<HTMLElement>(null);
  const { pathname } = useLocation();

  useEffect(() => {
    const open = row.current?.querySelector("[aria-current]");
    if (!row.current || !open) return;
    const edges = row.current.getBoundingClientRect();
    const tab = open.getBoundingClientRect();
    if (tab.right > edges.right) row.current.scrollLeft += tab.right - edges.right;
    if (tab.left < edges.left) row.current.scrollLeft -= edges.left - tab.left;
  }, [pathname]);

  return (
    <nav
      ref={row}
      aria-label={label}
      className="flex gap-3.5 overflow-x-auto border-b border-line [scrollbar-width:none]"
    >
      {tabs.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end ?? false}
          className={({ isActive }) =>
            cn(
              "border-b-2 px-1 py-3 text-sm font-medium whitespace-nowrap focus-visible:-outline-offset-2",
              isActive
                ? "border-accent text-accent"
                : "border-transparent text-muted hover:text-head"
            )
          }
        >
          {tab.label}
          {tab.count !== undefined && (
            <span className="figures ms-1.5 rounded-full bg-neutral-bg px-1.75 py-px text-2xs text-muted">
              {formatNumber(tab.count)}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

/** A few choices side by side, one in use: a status filter or a currency. */
export function SegmentedControl<V extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: V; label: string; count?: number }[];
  value: V;
  onChange: (value: V) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex max-w-full flex-wrap self-start gap-0.5 rounded-button bg-neutral-bg p-0.75"
    >
      {options.map((option) => {
        const on = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(option.value)}
            className={cn(
              "rounded-md px-2.75 py-1.25 text-xs font-medium whitespace-nowrap",
              on ? "bg-surface text-head shadow-card" : "text-muted hover:text-head"
            )}
          >
            {option.label}
            {option.count !== undefined && (
              <span
                className={cn("figures ms-1.5 text-2xs", on && "text-accent")}
              >
                {formatNumber(option.count)}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
