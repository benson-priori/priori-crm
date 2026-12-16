import { createContext, useContext } from "react";

import type { Role } from "@/lib/roles";
import type { Access } from "@/lib/sections";
import type { SessionContext } from "@/services/context";

export interface OrganisationContextValue {
  context: SessionContext;
  /** The person's role in this organisation. */
  role: Role;
  /**
   * Whether to offer something: its modules are on and the role is enough.
   * Only for what the app shows. The API decides.
   */
  can: (access: Access) => boolean;
  /** Load the settings again, after a save that changes them. */
  reload: () => void;
}

export const OrganisationContext =
  createContext<OrganisationContextValue | null>(null);

export function useOrganisation(): OrganisationContextValue {
  const value = useContext(OrganisationContext);
  if (!value) throw new Error("useOrganisation needs an OrganisationProvider");
  return value;
}
