/**
 * What the sign-in screens hand to each other in the router's state, which
 * is never part of the address. A reload keeps it; nothing secret is in it.
 */
import { linkedOrganisation, safePath } from "./redirects.ts";

export interface SignInState {
  /** Where the person was going. Always a path inside this app. */
  from: string;
  /** The organisation the link they followed was for. */
  organisation: string | null;
  email: string;
  remember: boolean;
}

/** Read it back. It may be missing or from an older build, so all is checked. */
export function readSignIn(state: unknown, search = ""): SignInState {
  const value = (state && typeof state === "object" ? state : {}) as Record<
    string,
    unknown
  >;
  const from = safePath(value.from);
  return {
    from,
    organisation:
      linkedOrganisation(search) ??
      (typeof value.organisation === "string" ? value.organisation : null) ??
      linkedOrganisation(from.split("?")[1] ?? ""),
    email: typeof value.email === "string" ? value.email : "",
    remember: value.remember === true,
  };
}
