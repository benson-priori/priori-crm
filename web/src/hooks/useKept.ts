import { useState } from "react";

/**
 * The newest data, or the last there was while more is on its way, so the
 * screen does not go blank. Never across scopes: that is something else.
 */
export function useKept<T>(data: T | undefined, scope: string): T | undefined {
  const [kept, setKept] = useState<{ scope: string; data: T }>();
  if (data !== undefined && (kept?.data !== data || kept.scope !== scope)) {
    setKept({ scope, data });
  }
  return data ?? (kept?.scope === scope ? kept.data : undefined);
}
