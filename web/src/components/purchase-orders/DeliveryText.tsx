import { cn } from "@/lib/cn";
import { daysBetween, plural } from "@/lib/formats";
import { useOrganisation } from "@/providers/organisation-context";

/** How far off a delivery is. Leave it out once everything has arrived. */
export function DeliveryText({ date }: { date: string }) {
  const { context } = useOrganisation();
  const days = daysBetween(context.reportingDate, date);
  return (
    <span
      className={cn(
        "figures text-xs font-medium whitespace-nowrap",
        days < 0 ? "text-bad" : "text-info"
      )}
    >
      {days < 0
        ? `${plural(-days, "day")} late`
        : days === 0
          ? "Due today"
          : `in ${plural(days, "day")}`}
    </span>
  );
}
