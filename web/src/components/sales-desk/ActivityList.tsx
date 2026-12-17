import {
  ArrowRightLeft,
  CircleCheck,
  CircleX,
  FileText,
  Mail,
  Phone,
  StickyNote,
  Users,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

import { TONES } from "@/components/ui/tones";
import { DateText } from "@/components/ui/Figures";
import { cn } from "@/lib/cn";
import { ACTIVITIES, type ActivityType } from "@/lib/sales-desk/activities";

const ICONS: Record<ActivityType, LucideIcon> = {
  call: Phone,
  email: Mail,
  meeting: Users,
  note: StickyNote,
  stage: ArrowRightLeft,
  quote: FileText,
  won: CircleCheck,
  lost: CircleX,
};

/** A small picture of what kind of activity it is. The word is beside it. */
export function ActivityIcon({ type }: { type: ActivityType }) {
  const Icon = ICONS[type];
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-7 shrink-0 place-items-center rounded-full",
        TONES[ACTIVITIES[type].tone]
      )}
    >
      <Icon size={14} />
    </span>
  );
}

interface Activity {
  type: ActivityType;
  note: string;
  activity_date: string;
  author: { name: string } | null;
}

/** What happened on a deal or with a company, the newest first. */
export function ActivityList<T extends Activity>({
  activities,
  about,
}: {
  activities: readonly T[];
  /** What it was about, such as the deal, when the list covers several. */
  about?: (activity: T) => ReactNode;
}) {
  return (
    <ol className="flex flex-col gap-3.5">
      {activities.map((activity, index) => (
        <li key={index} className="flex items-start gap-3">
          <ActivityIcon type={activity.type} />
          <div className="min-w-0 text-sm">
            <p className="break-words whitespace-pre-line text-head">
              {activity.note}
            </p>
            <p className="text-xs text-muted">
              {ACTIVITIES[activity.type].label} ·{" "}
              <DateText value={activity.activity_date} />
              {activity.author && ` · ${activity.author.name}`}
              {about && <> · {about(activity)}</>}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
