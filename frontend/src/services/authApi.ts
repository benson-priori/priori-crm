/**
 * Authentication API.
 *
 * Wraps the backend auth endpoints and persists tokens via auth-storage so the
 * shared API client (lib/api.ts) can attach the bearer header and refresh on
 * 401. The login/OTP UI should call these helpers.
 *
 * Response types derive from the generated OpenAPI contract (`@/lib/apiTypes`)
 * rather than hand-mirrored interfaces.
 */

import { apiPost, apiPostPublic } from "@/lib/api";
import type { Schema } from "@/lib/apiTypes";
import { clearTokens, getRefreshToken, setTokens, setAuthUser } from "@/lib/auth-storage";
import { announce } from "@/lib/session-channel";

export type AuthUser = Schema<"UserResponse">;
/** An organisation the person can work in, with their role there. */
export type OrganisationOption = Schema<"OrganisationOptionResponse">;

type MessageResponse = Schema<"MessageResponse">;
type TokenResponse = Schema<"TokenResponse">;
type SignInResponse = Schema<"SignInResponse">;

/**
 * The end of the code step: signed in to one organisation, or (several and
 * no default) asked to choose one with a short-lived choice token.
 */
export type SignInOutcome =
  | { kind: "signed-in"; user: AuthUser; organisation: OrganisationOption | null }
  | {
      kind: "choose";
      user: AuthUser;
      choiceToken: string;
      organisations: OrganisationOption[];
    };

function keepTokens(result: TokenResponse | SignInResponse): void {
  setTokens(result.access_token as string, result.refresh_token as string);
  setAuthUser(result.user);
}

/**
 * Step 1: validate credentials. The backend sends an OTP to the user's email
 * and returns a confirmation message (with the masked address).
 */
export async function login(email: string, password: string): Promise<string> {
  const result = await apiPostPublic<MessageResponse>("auth/login", {
    email,
    password,
  });
  return result.message;
}

/**
 * Resend the OTP verification code.
 */
export async function resendOtp(email: string): Promise<string> {
  const result = await apiPostPublic<MessageResponse>("auth/resend-otp", {
    email,
  });
  return result.message;
}

/**
 * Request a password-reset link. The backend always responds with the same
 * generic message regardless of whether the account exists (enumeration-safe),
 * so the caller should show that confirmation verbatim and never branch on it.
 */
export async function forgotPassword(email: string): Promise<string> {
  const result = await apiPostPublic<MessageResponse>("auth/forgot-password", {
    email,
  });
  return result.message;
}

/**
 * Complete a password reset with the emailed token and a new password.
 *
 * The endpoint issues no tokens (the user signs in normally afterwards) and
 * returns a generic 401 for any invalid / expired / used token. The field is
 * sent as `newPassword` to match the backend request alias.
 */
export async function resetPassword(
  token: string,
  newPassword: string
): Promise<string> {
  const result = await apiPostPublic<MessageResponse>("auth/reset-password", {
    token,
    newPassword,
  });
  return result.message;
}


/**
 * Step 2: verify the OTP. With one organisation (or a default, or a link
 * naming one with `organisation`) the tokens are kept and every later request
 * carries them; with several, the caller shows the choice.
 */
export async function verifyOtp(
  email: string,
  code: string,
  organisation?: string | null
): Promise<SignInOutcome> {
  const result = await apiPostPublic<SignInResponse>("auth/verify-otp", {
    email,
    code,
    organisation: organisation || null,
  });
  if (result.choice_token && !result.access_token) {
    return {
      kind: "choose",
      user: result.user,
      choiceToken: result.choice_token,
      organisations: result.organisations ?? [],
    };
  }
  keepTokens(result);
  return { kind: "signed-in", user: result.user, organisation: result.organisation ?? null };
}

/**
 * Step 3 (several organisations): spend the choice token on one of them.
 * `makeDefault` opens it at every later sign-in.
 */
export async function selectOrganisation(
  choiceToken: string,
  organisationId: string,
  makeDefault: boolean
): Promise<AuthUser> {
  const result = await apiPostPublic<TokenResponse>("auth/select-organisation", {
    choice_token: choiceToken,
    organisation_id: organisationId,
    make_default: makeDefault,
  });
  keepTokens(result);
  return result.user;
}

/**
 * Move this session to another of the person's organisations. The refresh
 * token is spent for a pair in the target; tabs sharing the pair are told.
 */
export async function switchOrganisation(organisationId: string): Promise<AuthUser> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) throw new Error("Sign in again to change organisation.");
  const result = await apiPostPublic<TokenResponse>("auth/switch-organisation", {
    organisation_id: organisationId,
    refresh_token: refreshToken,
  });
  keepTokens(result);
  announce({ type: "organisation-switched", organisationId });
  return result.user;
}

/**
 * Log out: revoke the refresh token server-side then clear the
 * in-memory tokens. Revocation is best-effort — the local session is cleared
 * regardless so a backend/network failure never traps the user signed in.
 */
export function logout(): void {
  const refreshToken = getRefreshToken();
  if (refreshToken) {
    // Fire-and-forget; the endpoint is idempotent and tolerates a bad token.
    void apiPost<MessageResponse>("auth/logout", {
      refresh_token: refreshToken,
    }).catch(() => {
      /* ignore: local sign-out below is what matters */
    });
  }
  announce({ type: "signed-out" });
  clearTokens();
}
