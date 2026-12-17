import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";

import { FullPageLoading } from "@/components/layout/FullPage";
import { SessionUnreachable } from "@/components/guards/SessionUnreachable";
import { isOperatorPath, OPERATOR } from "@/lib/platform";
import { HOME } from "@/lib/sections";
import { useAuth, useSession } from "@/providers/auth-context";
import { OrganisationProvider } from "@/providers/OrganisationProvider";
import { OwnerProfileProvider } from "@/providers/OwnerProfileProvider";

/** Everything behind the sign-in. */
export default function RequireAuth() {
  const session = useSession();
  const location = useLocation();

  switch (session.status) {
    case "starting":
      return <FullPageLoading />;
    case "unreachable":
      return <SessionUnreachable />;
    case "signed-out": {
      // Someone who signed out starts afresh; someone whose sign-in ended
      // goes back to where they were.
      const from = `${location.pathname}${location.search}${location.hash}`;
      return (
        <Navigate to="/login" replace state={session.chosen ? null : { from }} />
      );
    }
    case "signed-in": {
      const { userId, organisationId } = session.identity;
      // The operator is in no organisation, and nobody else is an operator.
      const operating = isOperatorPath(location.pathname);
      if (!organisationId) {
        return operating ? <Outlet /> : <Navigate to={OPERATOR} replace />;
      }
      if (operating) return <Navigate to={HOME} replace />;
      return <InOrganisation userId={userId} organisationId={organisationId} />;
    }
  }
}

/**
 * One person in one organisation. When either changes, everything inside is
 * removed first and the address changes before anything new is shown: the
 * old one may name a record of the previous organisation.
 */
function InOrganisation({
  userId,
  organisationId,
}: {
  userId: string;
  organisationId: string;
}) {
  const { pathAfterMove } = useAuth();
  const navigate = useNavigate();
  const { key: visit } = useLocation();
  const identity = `${userId}:${organisationId}`;

  const [shown, setShown] = useState({ identity, visit });
  if (shown.visit !== visit) setShown({ identity, visit });
  const moved = shown.identity !== identity;

  useEffect(() => {
    if (moved) void navigate(pathAfterMove(organisationId), { replace: true });
  }, [moved, navigate, pathAfterMove, organisationId]);

  if (moved) return <FullPageLoading />;
  return (
    <OrganisationProvider key={identity}>
      <OwnerProfileProvider>
        <Outlet />
      </OwnerProfileProvider>
    </OrganisationProvider>
  );
}
