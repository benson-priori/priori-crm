import { createContext, useContext, useEffect } from "react";

import type { Resource } from "@/hooks/useResource";
import type { OwnerProfile } from "@/services/owner";

export interface OwnerProfileContextValue {
  profile: Resource<OwnerProfile>;
  /** Address of the logo, when there is one and it has loaded. */
  logoUrl: string | undefined;
  request: () => void;
}

export const OwnerProfileContext =
  createContext<OwnerProfileContextValue | null>(null);

/** The organisation's details and logo. Loaded once, when a screen first asks. */
export function useOwnerProfile(): OwnerProfileContextValue {
  const value = useContext(OwnerProfileContext);
  if (!value) throw new Error("useOwnerProfile needs an OwnerProfileProvider");
  const { request } = value;
  useEffect(request, [request]);
  return value;
}
