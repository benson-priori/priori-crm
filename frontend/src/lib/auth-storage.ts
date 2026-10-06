/**
 * Token storage for authentication.
 *
 * Two persistence modes, controlled by the "Remember Me" checkbox:
 *
 *  1. **Session-only (default)** — tokens live in memory, mirrored to
 *     `sessionStorage` so a same-tab reload keeps working. Closing the browser
 *     ends the session.
 *
 *  2. **Remember-me** — tokens are persisted to `localStorage` so they survive
 *     browser restarts. The user stays signed in until they explicitly log out
 *     or the refresh token expires server-side.
 *
 * The shared API client (lib/api.ts) reads these to attach the Authorization
 * header and to refresh on 401.
 *
 * Tokens act in one organisation (their `org` claim). With remember-me, tabs
 * share the stored pair: when one tab refreshes or switches organisation the
 * others drop their in-memory copy (`reloadTokensFromStorage`) so none of
 * them presents a spent refresh token.
 */

const ACCESS_TOKEN_KEY = "priori.accessToken";
const REFRESH_TOKEN_KEY = "priori.refreshToken";
const REMEMBER_ME_KEY = "priori.rememberMe";
const AUTH_USER_KEY = "priori.authUser";

// In-memory token state.
let accessToken: string | null = null;
let refreshToken: string | null = null;

function store(): Storage {
  try {
    return isRemembered() ? localStorage : sessionStorage;
  } catch {
    return sessionStorage;
  }
}

export function isRemembered(): boolean {
  try {
    return localStorage.getItem(REMEMBER_ME_KEY) === "1";
  } catch {
    return false;
  }
}

export function setRememberMe(enabled: boolean): void {
  try {
    if (enabled) {
      localStorage.setItem(REMEMBER_ME_KEY, "1");
    } else {
      localStorage.removeItem(REMEMBER_ME_KEY);
    }
  } catch {
    /* storage unavailable */
  }
}

function readPersistedAccessToken(): string | null {
  try {
    return store().getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

function readPersistedRefreshToken(): string | null {
  try {
    return store().getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getAccessToken(): string | null {
  if (accessToken !== null) {
    return accessToken;
  }
  // Recover from a reload (session or persistent store).
  accessToken = readPersistedAccessToken();
  return accessToken;
}

export function getRefreshToken(): string | null {
  if (refreshToken !== null) {
    return refreshToken;
  }
  // Recover from a reload when remember-me is active.
  refreshToken = readPersistedRefreshToken();
  return refreshToken;
}

export function setTokens(newAccessToken: string, newRefreshToken?: string): void {
  setAccessToken(newAccessToken);
  if (newRefreshToken !== undefined) {
    refreshToken = newRefreshToken;
    try {
      store().setItem(REFRESH_TOKEN_KEY, newRefreshToken);
    } catch {
      /* storage unavailable */
    }
  }
}

export function setAccessToken(newAccessToken: string): void {
  accessToken = newAccessToken;
  try {
    store().setItem(ACCESS_TOKEN_KEY, newAccessToken);
  } catch {
    /* storage unavailable (e.g. private mode) — memory copy still works */
  }
}

export function clearTokens(): void {
  accessToken = null;
  refreshToken = null;
  try {
    sessionStorage.removeItem(ACCESS_TOKEN_KEY);
    sessionStorage.removeItem(REFRESH_TOKEN_KEY);
    sessionStorage.removeItem(AUTH_USER_KEY);
    localStorage.removeItem(ACCESS_TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
    localStorage.removeItem(AUTH_USER_KEY);
    localStorage.removeItem(REMEMBER_ME_KEY);
  } catch {
    /* ignore */
  }
}

export function isAuthenticated(): boolean {
  return getAccessToken() !== null;
}

/** Forget the in-memory tokens so the next read takes the stored pair. */
export function reloadTokensFromStorage(): void {
  accessToken = null;
  refreshToken = null;
}

/** The organisation the stored access token acts in (its `org` claim), if any. */
export function tokenOrganisationId(): string | null {
  const token = getAccessToken();
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const org = (JSON.parse(json) as { org?: unknown }).org;
    return typeof org === "string" ? org : null;
  } catch {
    return null;
  }
}

export function setAuthUser<T extends object>(user: T): void {
  try {
    store().setItem(AUTH_USER_KEY, JSON.stringify(user));
  } catch {
    /* storage unavailable */
  }
}

export function getAuthUser<T extends object = object>(): T | null {
  try {
    const data = store().getItem(AUTH_USER_KEY);
    return data ? JSON.parse(data) : null;
  } catch {
    return null;
  }
}
