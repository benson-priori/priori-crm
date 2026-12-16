/** Signing in, choosing and switching organisation, and passwords. */
import { apiPublic } from "@/lib/api";
import type { Schema } from "@/lib/schema";
import { openSession } from "@/lib/session";

export type OrganisationOption = Schema<"OrganisationOptionResponse">;
export type SignInResult = Schema<"SignInResponse">;

/** Step 1: check the password. The API emails a six-digit code. */
export function requestCode(email: string, password: string) {
  return apiPublic<unknown>("auth/login", { email, password });
}

export function resendCode(email: string) {
  return apiPublic<unknown>("auth/resend-otp", { email });
}

/**
 * Step 2: check the code. Signs in, or answers with a `choice_token` and the
 * organisations when the person belongs to several and has no default.
 */
export function verifyCode(input: {
  email: string;
  code: string;
  remember: boolean;
  organisation: string | null;
}): Promise<SignInResult> {
  return openSession<SignInResult>("auth/verify-otp", {
    email: input.email,
    code: input.code,
    organisation: input.organisation,
    remember_me: input.remember,
  } satisfies Schema<"VerifyOTPRequest">);
}

/** Step 3, with several organisations: sign in to one of them. */
export function chooseOrganisation(input: {
  choiceToken: string;
  organisationId: string;
  makeDefault: boolean;
  remember: boolean;
}) {
  return openSession<Schema<"TokenResponse">>("auth/select-organisation", {
    choice_token: input.choiceToken,
    organisation_id: input.organisationId,
    make_default: input.makeDefault,
    remember_me: input.remember,
  } satisfies Schema<"SelectOrganisationRequest">);
}

/** Move the sign-in, in every tab, to another of the person's organisations. */
export function switchOrganisation(organisationId: string) {
  return openSession<Schema<"TokenResponse">>("auth/switch-organisation", {
    organisation_id: organisationId,
  });
}

/** The answer is the same whether or not the address has an account. */
export function requestPasswordReset(email: string) {
  return apiPublic<unknown>("auth/forgot-password", { email });
}

export function resetPassword(token: string, newPassword: string) {
  return apiPublic<unknown>("auth/reset-password", {
    token,
    newPassword,
  } satisfies Schema<"ResetPasswordRequest">);
}
