/**
 * Route guard for the authenticated application shell.
 *
 * Redirects unauthenticated visitors to /login, preserving the location
 * they attempted to open (react-router `state.from`) so the login flow
 * can send them back after a successful sign-in.
 *
 * Also mounts the OwnerProfileProvider for every authenticated tenant
 * route: the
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

/**
 * The operator's own pages. The first is where it lands after signing in
 * and where any other URL sends it.
 */
const OPERATOR_PATHS = ["/settings/organisations", "/settings/platform-audit"];

export default function RequireAuth() {
  const { isAuthenticated, user } = useAuth();

  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  // Platform operators get their own shell (#62, ADR-0011): the operator
  // role is a disjoint authority axis with no tenant-data access, so the
  // tenant shells (Business Central, Sales Desk) are meaningless for it.
  // Its settings pages live under /settings/ so the system owner finds them
  // where settings are; every other URL, /settings included, routes to
  // them. Pinning the operator here rather than letting /settings fall
  // through also keeps it clear of the tenant Settings branch, which would
  // bounce it off useCanEditOwner. This mirrors the backend's role
  // isolation; the server-side gates remain authoritative.
  if (user?.role?.toLowerCase() === "platform_operator") {
    const onOperatorPage = OPERATOR_PATHS.some((path) =>
      location.pathname.startsWith(path)
    );
    if (!onOperatorPage) {
      return <Navigate to={OPERATOR_PATHS[0]} replace />;
    }

    // An operator has no organisation, so the organisation and owner-profile
    // providers would only fire /me/context and /owner/profile calls that are
    // refused (403 NO_ORGANISATION). These pages make no organisation-scoped
    // calls, so they mount without them.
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
