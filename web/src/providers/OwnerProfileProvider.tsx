import { useCallback, useMemo, useState, type ReactNode } from "react";

import { useObjectUrl } from "@/hooks/useObjectUrl";
import { useResource } from "@/hooks/useResource";
import { OwnerProfileContext } from "@/providers/owner-profile-context";
import { getOwnerLogo, getOwnerProfile } from "@/services/owner";

export function OwnerProfileProvider({ children }: { children: ReactNode }) {
  const [wanted, setWanted] = useState(false);
  const request = useCallback(() => setWanted(true), []);

  const profile = useResource(wanted ? "owner" : null, getOwnerProfile);
  // A new logo changes updatedAt, so it loads again.
  const version = profile.data?.hasLogo
    ? (profile.data.updatedAt ?? "1")
    : null;
  const logo = useResource(version, (signal) =>
    getOwnerLogo(version ?? "", signal)
  );
  const logoUrl = useObjectUrl(logo.data?.blob);

  const value = useMemo(
    () => ({ profile, logoUrl, request }),
    [profile, logoUrl, request]
  );
  return <OwnerProfileContext value={value}>{children}</OwnerProfileContext>;
}
