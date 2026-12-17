/**
 * The sign-in of this browser.
 *
 * The long-lived refresh token is in an httpOnly cookie that no script can
 * read (ADR-0023). Only the short-lived access token is here, in memory, so
 * a reload asks for a new one. All tabs share the cookie and therefore one
 * sign-in; they tell each other when it changes.
 *
 * Everything that replaces the cookie runs under one lock across tabs. A
 * refresh token works once, so two tabs must never present the same one.
 */
import { ApiError, toApiError } from "./errors.ts";
import { apiUrl, jsonInit, send } from "./http.ts";

export interface Identity {
  readonly userId: string;
  /** Null for a platform operator, who is outside every organisation. */
  readonly organisationId: string | null;
}

export type SessionState =
  | { readonly status: "starting" | "unreachable" }
  /** `chosen`: the person signed out, rather than the sign-in ending. */
  | { readonly status: "signed-out"; readonly chosen: boolean }
  | { readonly status: "signed-in"; readonly identity: Identity };

type Message =
  | { type: "signed-out" }
  | { type: "changed"; identity: Identity };

const COOKIE_SESSION = { "X-Session-Cookie": "1" };
const LOCK = "priori.session";
const CHANNEL = "priori.session";
// A flag without personal data: see `signOut`.
const SIGN_OUT_PENDING = "priori.signOutPending";

let accessToken: string | null = null;
let state: SessionState = { status: "starting" };
// Moves on every sign-in and sign-out, so a late answer cannot undo one.
let generation = 0;
const listeners = new Set<() => void>();

export const getSessionState = (): SessionState => state;
export const getAccessToken = (): string | null => accessToken;

export function subscribeToSession(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function sameIdentity(a: SessionState, b: SessionState): boolean {
  return (
    a.status === "signed-in" &&
    b.status === "signed-in" &&
    a.identity.userId === b.identity.userId &&
    a.identity.organisationId === b.identity.organisationId
  );
}

function setState(next: SessionState): void {
  // The same person in the same place is no change: nothing re-renders
  // when a token is refreshed.
  if (sameIdentity(state, next)) return;
  state = next;
  for (const listener of listeners) listener();
}

/** Who a token is for. Read for display and guards; the API checks it. */
export function readIdentity(token: string): Identity | null {
  try {
    const payload = token.split(".")[1] ?? "";
    const claims = JSON.parse(
      atob(payload.replace(/-/g, "+").replace(/_/g, "/"))
    ) as { sub?: unknown; org?: unknown };
    if (typeof claims.sub !== "string") return null;
    return {
      userId: claims.sub,
      organisationId: typeof claims.org === "string" ? claims.org : null,
    };
  } catch {
    return null;
  }
}

function accept(token: unknown): boolean {
  const identity = typeof token === "string" ? readIdentity(token) : null;
  if (!identity) return false;
  accessToken = token as string;
  setState({ status: "signed-in", identity });
  return true;
}

function forget(chosen: boolean): void {
  generation += 1;
  accessToken = null;
  setState({ status: "signed-out", chosen });
}

function locked<T>(work: () => Promise<T>): Promise<T> {
  return typeof navigator !== "undefined" && navigator.locks
    ? navigator.locks.request(LOCK, work)
    : work();
}

function postSession(path: string, body: unknown): Promise<Response> {
  const init = jsonInit("POST", body);
  return send(apiUrl(path), {
    ...init,
    headers: { ...init.headers, ...COOKIE_SESSION },
    // Finish even if the page is closed: the browser must receive the
    // replacement cookie, or the next visit presents a spent one.
    keepalive: true,
  });
}

/* Refreshing */

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** How often to try again when another tab refreshed a moment ago. */
const RACE_DELAYS_MS = [300, 900, 2000];

let refreshing: Promise<boolean> | null = null;

/**
 * Get a new access token from the cookie. False when the sign-in is over.
 * Throws an ApiError, and changes nothing, when the server cannot answer.
 */
export function refreshSession(): Promise<boolean> {
  refreshing ??= locked(refresh).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function refresh(): Promise<boolean> {
  const started = generation;
  if (signOutPending()) {
    await endCookieSession();
    forget(true);
    return false;
  }
  for (const delay of [...RACE_DELAYS_MS, null]) {
    const response = await postSession("auth/refresh", {});
    if (generation !== started) return false;
    if (response.ok) {
      const body = (await response.json().catch(() => null)) as {
        access_token?: unknown;
      } | null;
      if (generation !== started) return false;
      if (accept(body?.access_token)) return true;
      throw new ApiError("The server sent an unexpected answer.", 0);
    }
    if (response.status === 401 || response.status === 403) {
      forget(false);
      return false;
    }
    const error = await toApiError(response);
    if (error.code !== "SESSION_REFRESHED" || delay === null) throw error;
    await wait(delay);
  }
  return false;
}

/** On load: continue the sign-in of this browser, if there is one. */
export async function startSession(): Promise<void> {
  if (state.status === "signed-in") return;
  setState({ status: "starting" });
  try {
    await refreshSession();
  } catch {
    if (getSessionState().status === "starting") {
      setState({ status: "unreachable" });
    }
  }
}

/* Signing in and moving */

/**
 * Call an endpoint that signs in or moves the session, and use its token.
 * The answer is returned as it is; without a token nothing changes.
 */
export async function openSession<T extends { access_token?: string | null }>(
  path: string,
  body: unknown
): Promise<T> {
  return locked(async () => {
    const response = await postSession(path, body);
    if (!response.ok) throw await toApiError(response);
    const result = (await response.json()) as T;
    const identity = result.access_token && readIdentity(result.access_token);
    if (identity) {
      generation += 1;
      setSignOutPending(false);
      accept(result.access_token);
      announce({ type: "changed", identity });
    }
    return result;
  });
}

/* Signing out */

function signOutPending(): boolean {
  try {
    // eslint-disable-next-line no-restricted-globals -- a flag, no data
    return localStorage.getItem(SIGN_OUT_PENDING) === "1";
  } catch {
    return false;
  }
}

function setSignOutPending(pending: boolean): void {
  try {
    /* eslint-disable no-restricted-globals -- a flag, no data */
    if (pending) localStorage.setItem(SIGN_OUT_PENDING, "1");
    else localStorage.removeItem(SIGN_OUT_PENDING);
    /* eslint-enable no-restricted-globals */
  } catch {
    /* storage is off: the server call below still signs out */
  }
}

async function endCookieSession(): Promise<void> {
  const response = await postSession("auth/logout", {});
  if (!response.ok) throw await toApiError(response);
  setSignOutPending(false);
}

/**
 * Sign out here and in every other tab, at once.
 *
 * Only the server can remove the cookie. If it cannot be reached, a flag
 * makes the next visit finish signing out instead of signing back in.
 */
export function signOut(): void {
  setSignOutPending(true);
  forget(true);
  announce({ type: "signed-out" });
  void locked(async () => {
    if (signOutPending()) await endCookieSession();
  }).catch(() => undefined);
}

/* Other tabs */

let channel: BroadcastChannel | null = null;

function announce(message: Message): void {
  channel?.postMessage(message);
}

/** Follow what other tabs do with the shared sign-in. */
export function followOtherTabs(): () => void {
  if (typeof BroadcastChannel === "undefined") return () => undefined;
  const opened = new BroadcastChannel(CHANNEL);
  channel = opened;
  opened.onmessage = (event: MessageEvent<Message>) => {
    if (event.data.type === "signed-out") {
      forget(true);
    } else if (
      !sameIdentity(state, {
        status: "signed-in",
        identity: event.data.identity,
      })
    ) {
      refreshSession().catch(() => undefined);
    }
  };
  return () => {
    opened.close();
    if (channel === opened) channel = null;
  };
}
