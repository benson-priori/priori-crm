/**
 * Tells the other tabs of this browser what happened to the shared session.
 *
 * With "Remember me" every tab reads the same stored token pair. When one
 * tab refreshes it (the refresh token is spent on every use) or moves to
 * another organisation, the other tabs must drop their in-memory copy and,
 * after a switch, show the new organisation, or their next request would be
 * refused. Session-only sign-ins keep a pair per tab and ignore the messages.
 */

import { isRemembered, reloadTokensFromStorage } from "@/lib/auth-storage";

export type SessionMessage =
  | { type: "tokens-rotated" }
  | { type: "organisation-switched"; organisationId: string }
  | { type: "signed-out" };

const CHANNEL = "priori.session";

let channel: BroadcastChannel | null = null;

function open(): BroadcastChannel | null {
  if (channel) return channel;
  if (typeof BroadcastChannel === "undefined") return null;
  channel = new BroadcastChannel(CHANNEL);
  return channel;
}

/** Tell the other tabs (only when they share this tab's tokens). */
export function announce(message: SessionMessage): void {
  if (!isRemembered()) return;
  try {
    open()?.postMessage(message);
  } catch {
    /* a closed channel: nothing to tell */
  }
}

/**
 * Listen for the other tabs. The in-memory tokens are dropped before the
 * listener runs, so anything it fetches uses the stored pair.
 */
export function listen(listener: (message: SessionMessage) => void): () => void {
  const target = open();
  if (!target) return () => undefined;
  const handle = (event: MessageEvent<SessionMessage>) => {
    if (!isRemembered()) return;
    reloadTokensFromStorage();
    listener(event.data);
  };
  target.addEventListener("message", handle);
  return () => target.removeEventListener("message", handle);
}
