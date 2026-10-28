/**
 * Auth context + hook
 *
 * Kept separate from the AuthProvider component so the provider file exports
 * only a component (eslint react-refresh/only-export-components). The provider
 * lives in hooks/useAuth.tsx and supplies this context's value.
 */

import { createContext, useContext } from "react";

import type { AuthUser, SignInOutcome } from "@/services/authApi";

/**
 * Roles allowed to edit organisation-wide settings (the owner profile + logo).
 * Mirrors the backend's _WRITE_ROLES on the owner router (MANAGER/ADMIN), so
 * the UI only offers edit controls the backend will actually accept.
 */
const OWNER_WRITE_ROLES = new Set(["manager", "admin"]);

export interface AuthContextValue {
  user: AuthUser | null;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  resendOtp: (email: string) => Promise<void>;
  /** `organisation` is a slug from a link (?org=) to land in, if a member. */
  verifyOtp: (email: string, code: string, organisation?: string | null) => Promise<SignInOutcome>;
  /** Finish signing in to the organisation chosen after the code step. */
  selectOrganisation: (
    choiceToken: string,
    organisationId: string,
    makeDefault: boolean
  ) => Promise<AuthUser>;
  /** Move the session to another of the person's organisations. */
  switchOrganisation: (organisationId: string) => Promise<AuthUser>;
  logout: () => void;
  /** Merge fresh fields (e.g. a changed role) into the signed-in user. */
  updateUser: (changes: Partial<AuthUser>) => void;
}

export const AuthContext = createContext<AuthContextValue | undefined>(
  undefined
);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (ctx === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}

/**
 * Whether the current user may edit the owner profile / logo
 * Read-only for everyone else, matching the backend authorisation.
 */
export function useCanEditOwner(): boolean {
  const { user } = useAuth();
  return user !== null && OWNER_WRITE_ROLES.has(user.role.toLowerCase());
}
