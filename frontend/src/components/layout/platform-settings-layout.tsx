/**
 * Settings sections for the platform operator (ADR-0011).
 *
 * The operator's administration lives under `/settings/` like every other
 * settings screen, so the system owner finds it where settings are rather
 * than at an address nothing links to. It keeps the operator chrome around
 * it (`PlatformLayout`): the two authority axes stay visually distinct, and
 * the operator holds no organisation, so the tenant shell -- whose header
 * reads `useOrganisation()` -- cannot host these pages.
 *
 * Module access is not a section of its own: entitlements belong to one
 * organisation and open from its row in Organisations.
 *
 * Same tab strip as `settings-layout.tsx`. Kept separate rather than shared
 * because that one resolves its tabs from the organisation's modules and
 * the member's role, neither of which an operator has.
 */

import { NavLink, Outlet } from "react-router-dom";

import { cn } from "@/lib/utils";
import { ITEM_ACTIVE, ITEM_BASE, ITEM_IDLE } from "./sidebar-styles";

const TABS = [
  { path: "/settings/organisations", label: "Organisations" },
  { path: "/settings/platform-audit", label: "Audit trail" },
];

export default function PlatformSettingsLayout() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6">
      {/* Scrolls sideways on narrow screens rather than widening the page. */}
      <nav
        aria-label="Settings sections"
        className="bg-gray-100 flex w-fit max-w-full items-center gap-1 rounded-lg border border-gray-200 overflow-x-auto shrink-0 transition-all duration-200"
      >
        {TABS.map((tab) => (
          <NavLink
            key={tab.path}
            to={tab.path}
            className={({ isActive }) =>
              cn(ITEM_BASE, "shrink-0 whitespace-nowrap", isActive ? ITEM_ACTIVE : ITEM_IDLE)
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
