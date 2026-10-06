/**
 * SettingsLayout — the owner Settings section (issue #58 / ADR-0011).
 *
 * A real settings home for the organisation: business details + branding
 * (Organisation), document defaults (Documents) and the read-only module
 * entitlements granted by the platform operator (Modules, admin only).
 *
 * Access mirrors the backend: the owner profile writes require MANAGER or
 * ADMIN (useCanEditOwner), so members are bounced to the dashboard. The
 * Modules tab additionally requires ADMIN, matching the backend's
 * require_role(ADMIN) gate on GET /owner/modules.
 */

import { Navigate, NavLink, Outlet } from "react-router-dom";

import { useAuth, useCanEditOwner } from "@/hooks/auth-context";
import { useModuleEnabled } from "@/hooks/useModuleAccess";
import { cn } from "@/lib/utils";
import { ITEM_ACTIVE, ITEM_BASE, ITEM_IDLE } from "./sidebar-styles";



export default function SettingsLayout() {
  const { user } = useAuth();
  const canEdit = useCanEditOwner();
  const salesDeskEnabled = useModuleEnabled("sales_desk");

  const isAdmin = user?.role?.toLowerCase() === "admin";

  if (!canEdit) {
    return <Navigate to="/dashboard" replace />;
  }

  // Branding, Colours and Locale are readable by managers and editable by
  // admins (the API returns canEdit per section); Money and tax, Documents
  // and Sales Desk are editable by both. Security, Members, Modules and
  // History are admin-only, matching their backend gates. Products are not
  // an organisation setting.
  const tabs = [
    { path: "/settings/organisation", label: "Organisation" },
    { path: "/settings/branding", label: "Branding" },
    { path: "/settings/colours", label: "Colours" },
    { path: "/settings/locale", label: "Locale & formats" },
    { path: "/settings/money", label: "Money & tax" },
    { path: "/settings/documents", label: "Documents" },
    ...(salesDeskEnabled ? [{ path: "/settings/sales-desk", label: "Sales Desk" }] : []),
    ...(isAdmin
      ? [
          { path: "/settings/security", label: "Security" },
          { path: "/settings/members", label: "Members" },
          { path: "/settings/modules", label: "Modules" },
          { path: "/settings/history", label: "History" },
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-6">
      {/* Scrolls sideways on narrow screens rather than widening the page. */}
      <nav
        aria-label="Settings sections"
        className="bg-gray-100 flex w-fit max-w-full items-center gap-1 rounded-lg border border-gray-200 overflow-x-auto shrink-0 transition-all duration-200"
      >
        {tabs.map((tab) => (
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
