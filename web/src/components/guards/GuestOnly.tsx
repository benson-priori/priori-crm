import { Navigate, Outlet, useLocation } from "react-router-dom";

import { SessionUnreachable } from "@/components/guards/SessionUnreachable";
import { FullPageLoading } from "@/components/layout/FullPage";
import { readSignIn } from "@/lib/sign-in";
import { useSession } from "@/providers/auth-context";

/** The sign-in screens. Someone who is signed in goes on to where they were going. */
export function GuestOnly() {
  const session = useSession();
  const { state, search } = useLocation();
  if (session.status === "starting") return <FullPageLoading />;
  if (session.status === "unreachable") return <SessionUnreachable />;
  if (session.status === "signed-out") return <Outlet />;

  const { from, organisation } = readSignIn(state, search);
  const target = new URL(from, window.location.origin);
  if (organisation) target.searchParams.set("org", organisation);
  return (
    <Navigate to={`${target.pathname}${target.search}${target.hash}`} replace />
  );
}
