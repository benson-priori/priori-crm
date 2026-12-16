import { ChevronDown } from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";

import { Menu } from "@/components/ui/Menu";
import { cn } from "@/lib/cn";
import { SETTINGS_GROUPS, SETTINGS_PAGES } from "@/lib/settings/pages";
import { useOrganisation } from "@/providers/organisation-context";

/** The pages of Settings this person may open: a list, or a menu on small screens. */
export function SettingsNav() {
  const { can } = useOrganisation();
  const { pathname } = useLocation();
  const groups = SETTINGS_GROUPS.map(({ label, pages }) => ({
    label,
    pages: pages.map((key) => SETTINGS_PAGES[key]).filter(can),
  })).filter(({ pages }) => pages.length > 0);
  const current = groups
    .flatMap(({ pages }) => pages)
    .find(({ path }) => path === pathname.replace(/\/$/, ""));

  return (
    <nav aria-label="Settings">
      <div className="lg:hidden">
        <Menu
          label="Settings pages"
          className="flex h-10 w-full items-center gap-2 rounded-button border border-line-2 bg-surface px-3 text-md font-medium text-head shadow-control"
          items={groups.flatMap(({ label, pages }) => [
            { heading: label },
            ...pages.map(({ path, label: name, icon }) => ({
              label: name,
              icon,
              to: path,
              checked: path === current?.path,
            })),
          ])}
        >
          {current && (
            <current.icon size={15} aria-hidden className="text-muted" />
          )}
          <span className="flex-1 text-start">
            {current?.label ?? "Choose a page"}
          </span>
          <span className="sr-only">, choose a settings page</span>
          <ChevronDown size={14} aria-hidden className="text-muted" />
        </Menu>
      </div>
      <div className="sticky top-20 flex flex-col gap-4 max-lg:hidden">
        {groups.map(({ label, pages }) => (
          <section key={label} aria-label={label}>
            <p
              aria-hidden
              className="mb-1 px-2.5 text-2xs font-semibold tracking-[0.07em] text-muted uppercase"
            >
              {label}
            </p>
            <ul className="flex flex-col gap-px">
              {pages.map(({ path, label: name, icon: Icon }) => (
                <li key={path}>
                  <NavLink
                    to={path}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center gap-2.5 rounded-button px-2.5 py-1.75 text-base",
                        isActive
                          ? "bg-surface font-medium text-accent shadow-card"
                          : "text-text hover:bg-neutral-bg hover:text-head"
                      )
                    }
                  >
                    <Icon size={15} aria-hidden className="shrink-0" />
                    {name}
                  </NavLink>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </nav>
  );
}
