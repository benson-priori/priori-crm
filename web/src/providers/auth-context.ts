import { createContext, useContext, useSyncExternalStore } from "react";

import { getSessionState, subscribeToSession } from "@/lib/session";
import type { OrganisationOption } from "@/services/auth";

/** The step between the code and the sign-in, for people in several organisations. */
export interface PendingChoice {
  choiceToken: string;
  organisations: OrganisationOption[];
  remember: boolean;
}

export interface AuthContextValue {
  /** Kept in memory only: after a reload the person signs in again. */
  choice: PendingChoice | null;
  setChoice: (choice: PendingChoice | null) => void;
  /** Switch organisation in every tab, then open `path` in this one. */
  switchTo: (organisationId: string, path?: string) => Promise<void>;
  /** Where this tab goes once it is in `organisationId`. */
  pathAfterMove: (organisationId: string) => string;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth needs an AuthProvider");
  return value;
}

/** Whether someone is signed in, and who and where. */
export function useSession() {
  return useSyncExternalStore(subscribeToSession, getSessionState);
}
