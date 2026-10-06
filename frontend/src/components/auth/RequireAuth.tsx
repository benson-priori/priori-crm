/**
 * Route guard for the authenticated application shell.
 *
 * Redirects unauthenticated visitors to /login, preserving the location
 * they attempted to open (react-router `state.from`) so the login flow
 * can send them back after a successful sign-in.
 *
 * Also mounts the OwnerProfileProvider for every authenticated route: the
 * per-owner module entitlements (`profile.enabledModules`) gate navigation
 * and routes in BOTH shells — the Business Central layout and the Sales
 * Desk layout — so the provider must sit above the point where the two
 * route trees split, not inside one of them.
 */

// import { Outlet } from "react-router-dom";

import { useAuth } from "@/hooks/auth-context";
import { OrganisationProvider } from "@/hooks/OrganisationProvider";
import { OwnerProfileProvider } from "@/hooks/OwnerProfileProvider";
import { Navigate, Outlet, useLocation } from "react-router-dom";

export default function RequireAuth() {
  const { isAuthenticated, user } = useAuth();

  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  // Platform operators get their own console shell (#62, ADR-0011): the
  // operator role is a disjoint authority axis with no tenant-data access,
  // so the tenant shells (Business Central, Sales Desk) are meaningless for
  // it and every tenant URL routes to /platform. This mirrors the backend's
  // role isolation; the server-side gates remain authoritative.
  if (
    user?.role?.toLowerCase() === "platform_operator" &&
    !location.pathname.startsWith("/platform")
  ) {
    return <Navigate to="/platform" replace />;
  }

  // An operator has no organisation, so the organisation and owner-profile
  // providers would only fire /me/context and /owner/profile calls that are
  // refused (403 NO_ORGANISATION). The console makes no organisation-scoped
  // calls, so it mounts without them.
  if (user?.role?.toLowerCase() === "platform_operator") {
    return <Outlet />;
  }

  // OrganisationProvider applies the organisation's settings and the
  // person's preferences to every authenticated screen (see its header).
  return (
    <OrganisationProvider>
      <OwnerProfileProvider>
        <Outlet />
      </OwnerProfileProvider>
    </OrganisationProvider>
  );
}
