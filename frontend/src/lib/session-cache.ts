/**
 * The last session context, remembered per person so a reload paints the
 * organisation's colours and formats at once. Cleared on sign-out.
 */

import type { SessionContext } from "@/services/settingsApi";

const CACHE_KEY = "priori.sessionContext";

export function readCachedSessionContext(userId: string | undefined): SessionContext | null {
  if (!userId) return null;
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    const cached = raw ? (JSON.parse(raw) as SessionContext) : null;
    return cached?.user?.id === userId ? cached : null;
  } catch {
    return null;
  }
}

export function writeCachedSessionContext(context: SessionContext | null): void {
  try {
    if (context) localStorage.setItem(CACHE_KEY, JSON.stringify(context));
    else localStorage.removeItem(CACHE_KEY);
  } catch {
    /* storage unavailable (private mode, quota) */
  }
}
