/** Amounts and dates, written the way the organisation and the person chose. */
import { cn } from "@/lib/cn";
import {
  daysBetween,
  formatDate,
  formatDateTime,
  moneyParts,
  plural,
  type Amount,
} from "@/lib/formats";
import { useOrganisation } from "@/providers/organisation-context";

/**
 * An amount in its own currency. There is no version that adds several up:
 * amounts in different currencies are listed, never summed.
 */
export function Money({
  amount,
  currency,
  className,
}: {
  amount: Amount;
  currency: string;
  className?: string;
}) {
  const { label, figure } = moneyParts(amount, currency);
  return (
    <span className={cn("figures whitespace-nowrap", className)}>
      <span className="text-[0.85em] font-normal text-muted">{label}</span>{" "}
      {figure}
    </span>
  );
}

/**
 * Only the figure, for a table or a statement that is all in one currency.
 * The currency has to be said beside it.
 */
export function AmountText({ amount }: { amount: Amount }) {
  return (
    <span className="figures whitespace-nowrap">
      {moneyParts(amount, "").figure}
    </span>
  );
}

const NONE = "—";

/** A date, or with `time` a moment. An empty one is a dash. */
export function DateText({
  value,
  time = false,
}: {
  value: string | null | undefined;
  time?: boolean;
}) {
  if (!value) return NONE;
  return (
    <time dateTime={value} className="whitespace-nowrap">
      {time ? formatDateTime(value) : formatDate(value)}
    </time>
  );
}

/**
 * How far off a due date is: days left in blue, overdue in red. Leave it out
 * for a record that is settled or cancelled.
 */
export function DueText({
  date,
  asOf,
}: {
  date: string;
  /** Count from this day, such as the last one of a statement, not today. */
  asOf?: string;
}) {
  // The organisation's own "today", not this computer's.
  const { context } = useOrganisation();
  const today = context.reportingDate;
  const days = daysBetween(asOf ?? today, date);
  return (
    <span
      className={cn(
        "figures text-xs font-medium whitespace-nowrap",
        days < 0 ? "text-bad" : "text-info"
      )}
    >
      {days < 0
        ? `${plural(-days, "day")} overdue`
        : days === 0
          ? date === today
            ? "Due today"
            : "Due that day"
          : `${plural(days, "day")} left`}
    </span>
  );
}
