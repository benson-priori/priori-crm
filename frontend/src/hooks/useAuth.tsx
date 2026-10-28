/**
 * Authentication provider
 *
 * Centralises the login → OTP → token flow so pages and the route guard share
 * one source of truth for "is the user signed in" and for the current user.
 * Tokens themselves are owned by lib/auth-storage (in-memory); this
 * provider only tracks the derived authentication state and the user profile.
 *
 * The context object and the useAuth hook live in hooks/auth-context.ts so
 * this file exports only a component (react-refresh/only-export-components).
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { AuthContext, type AuthContextValue } from "@/hooks/auth-context";
import { setAuthFailureHandler } from "@/lib/api";
import { isAuthenticated as hasToken } from "@/lib/auth-storage";
import {
  login as loginRequest,
  resendOtp as resendOtpRequest,
  logout as logoutRequest,
  selectOrganisation as selectOrganisationRequest,
  switchOrganisation as switchOrganisationRequest,
  verifyOtp as verifyOtpRequest,
  type AuthUser,
} from "@/services/authApi";
import { clearTokens, getAuthUser, setAuthUser } from "@/lib/auth-storage";
import { writeCachedSessionContext } from "@/lib/session-cache";
import { listen } from "@/lib/session-channel";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(getAuthUser());
  const [authed, setAuthed] = useState<boolean>(hasToken());

  // Bridge unrecoverable 401s from the (non-React) API client into React.
  // Flipping auth state to false makes RequireAuth render a react-router
  // <Navigate to="/login"> on the next render — a client-side redirect with
  // NO full-page reload, so in-memory state and the bootstrap are preserved.
  useEffect(() => {
    setAuthFailureHandler(() => {
      setUser(null);
      setAuthed(false);
    });
    return () => setAuthFailureHandler(null);
  }, []);

  // Signing out in another tab that shares these tokens signs this one out.
  useEffect(
    () =>
      listen((message) => {
        if (message.type === "signed-out") {
          clearTokens();
          writeCachedSessionContext(null);
          setUser(null);
          setAuthed(false);
        }
      }),
    []
  );

  const login = useCallback(async (email: string, password: string) => {
    await loginRequest(email, password);
  }, []);

  const resendOtp = useCallback(async (email: string) => {
    await resendOtpRequest(email);
  }, []);

  const verifyOtp = useCallback(
    async (email: string, code: string, organisation?: string | null) => {
      const outcome = await verifyOtpRequest(email, code, organisation);
      if (outcome.kind === "signed-in") {
        setUser(outcome.user);
        setAuthed(true);
      }
      return outcome;
    },
    []
  );

  const selectOrganisation = useCallback(
    async (choiceToken: string, organisationId: string, makeDefault: boolean) => {
      const signedIn = await selectOrganisationRequest(choiceToken, organisationId, makeDefault);
      setUser(signedIn);
      setAuthed(true);
      return signedIn;
    },
    []
  );

  const switchOrganisation = useCallback(async (organisationId: string) => {
    const switched = await switchOrganisationRequest(organisationId);
    setUser(switched);
    return switched;
  }, []);

  const logout = useCallback(() => {
    logoutRequest();
    writeCachedSessionContext(null);
    setUser(null);
    setAuthed(false);
  }, []);

  const updateUser = useCallback((changes: Partial<AuthUser>) => {
    setUser((prev) => {
      if (!prev) return prev;
      const next = { ...prev, ...changes };
      setAuthUser(next);
      return next;
    });
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: authed,
      login,
      resendOtp,
      verifyOtp,
      selectOrganisation,
      switchOrganisation,
      logout,
      updateUser,
    }),
    [user, authed, login, resendOtp, verifyOtp, selectOrganisation, switchOrganisation, logout, updateUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
