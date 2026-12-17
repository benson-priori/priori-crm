import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { cn } from "@/lib/cn";
import {
  SECTIONS,
  type NavGroup,
  type Section,
  type SectionKey,
} from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

const ITEM =
  "flex w-full items-center gap-2.75 rounded-button px-2.5 py-2 text-start text-base font-medium text-plum-text hover:bg-white/6 hover:text-white focus-visible:-outline-offset-2 focus-visible:outline-accent-glow";

/** Home pages would otherwise match every address below them. */
const EXACT: readonly string[] = [SECTIONS.dashboard.path, SECTIONS.desk.path];

const within = (pathname: string, { path }: Section) =>
  pathname === path || (!EXACT.includes(path) && pathname.startsWith(`${path}/`));

/** What needs attention, per section. `says` is read out after the number. */
export type NavBadges = Partial<
  Record<SectionKey, { count: number; says: string }>
>;

/** The menu of a shell, with only what this person can open. */
export function SidebarNav({
  label,
  groups,
  badges = {},
}: {
  label: string;
  groups: readonly NavGroup[];
  badges?: NavBadges | undefined;
}) {
  const { can } = useOrganisation();
  return (
    <nav aria-label={label} className="flex flex-col gap-0.5">
      {groups.map((group) => {
        const sections = group.sections.filter((key) => can(SECTIONS[key]));
        if (sections.length === 0) return null;
        return group.label ? (
          <Group key={group.label} group={group} sections={sections} />
        ) : (
          sections.map((key) => (
            <Item key={key} section={SECTIONS[key]} badge={badges[key]} />
          ))
        );
      })}
    </nav>
  );
}

function Item({
  section,
  sub = false,
  badge,
}: {
  section: Section;
  sub?: boolean;
  badge?: NavBadges[SectionKey];
}) {
  const Icon = section.icon;
  return (
    <NavLink
      to={section.path}
      end={EXACT.includes(section.path)}
      className={({ isActive }) =>
        cn(
          ITEM,
          sub && "relative py-1.75 text-sm",
          isActive
            ? sub
              ? "bg-accent-glow/16 text-white before:absolute before:inset-y-2 before:-start-1.5 before:w-0.75 before:rounded-e before:bg-accent-glow [&_svg]:text-accent-glow"
              : "bg-white/9 text-white [&_svg]:text-white"
            : "[&_svg]:text-plum-muted"
        )
      }
    >
      <Icon size={16} aria-hidden className="shrink-0" />
      {section.label}
      {badge && badge.count > 0 && (
        <span
          title={`${badge.count} ${badge.says}`}
          className="figures ms-auto rounded-full bg-accent-glow/20 px-1.75 py-px text-2xs text-white"
        >
          {badge.count}
          <span className="sr-only"> {badge.says}</span>
        </span>
      )}
    </NavLink>
  );
}

function Group({
  group: { label, icon: Icon },
  sections,
}: {
  group: NavGroup;
  sections: readonly SectionKey[];
}) {
  const id = useId();
  const { pathname } = useLocation();
  const current = sections.some((key) => within(pathname, SECTIONS[key]));
  // Opens by itself for the page that is showing, until the person decides.
  const [chosen, setChosen] = useState<boolean>();
  const open = chosen ?? current;
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setChosen(!open)}
        className={cn(ITEM, current && "text-white")}
      >
        {Icon && (
          <Icon size={16} aria-hidden className="shrink-0 text-plum-muted" />
        )}
        {label}
        <ChevronDown
          size={14}
          aria-hidden
          className={cn(
            "ms-auto shrink-0 text-plum-muted transition-transform",
            !open && "-rotate-90 rtl:rotate-90"
          )}
        />
      </button>
      <div id={id} hidden={!open} className="mx-1.5 my-0.5 space-y-0.5">
        {sections.map((key) => (
          <Item key={key} section={SECTIONS[key]} sub />
        ))}
      </div>
    </div>
  );
}
