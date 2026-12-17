/**
 * Requests as the signed-in person, in the organisation this tab shows.
 *
 * - A 401 gets one new access token and one retry.
 * - If the sign-in or the organisation changed meanwhile, the answer is
 *   thrown away (SessionChangedError): data of one organisation never
 *   reaches a page of another, and a save is never repeated in the new one.
 * - Reads are tried again when the connection drops; saves never are.
 */
import { ApiError, SessionChangedError, toApiError } from "./errors.ts";
import { responseFilename } from "./files.ts";
import { apiUrl, jsonInit, send } from "./http.ts";
import type { Query } from "./query.ts";
import {
  getAccessToken,
  getSessionState,
  refreshSession,
  sameIdentity,
  type SessionState,
} from "./session.ts";

export type { Query } from "./query.ts";

interface Watcher {
  /** The version of the organisation's settings, on every answer. */
  onSettingsVersion: (version: number) => void;
  /** The organisation was suspended, or the person was removed from it. */
  onOrganisationUnavailable: (message: string) => void;
}
let watcher: Watcher | null = null;

export function watchResponses(next: Watcher): () => void {
  watcher = next;
  return () => {
    if (watcher === next) watcher = null;
  };
}

const RETRY_DELAYS_MS = [500, 1500];

async function sendWithRetries(
  url: string,
  init: RequestInit
): Promise<Response> {
  const delays = init.method === "GET" ? RETRY_DELAYS_MS : [];
  for (const delay of delays) {
    try {
      return await send(url, init);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      await new Promise((done) => setTimeout(done, delay));
      init.signal?.throwIfAborted();
    }
  }
  return send(url, init);
}

function signedRequest(
  url: string,
  init: RequestInit,
  session: SessionState
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${getAccessToken() ?? ""}`);
  if (session.status === "signed-in" && session.identity.organisationId) {
    headers.set("X-Organisation-Id", session.identity.organisationId);
  }
  return sendWithRetries(url, { ...init, headers });
}

async function request(url: string, init: RequestInit): Promise<Response> {
  const session = getSessionState();
  const unchanged = () => sameIdentity(session, getSessionState());
  if (session.status !== "signed-in") throw new SessionChangedError();

  const token = getAccessToken();
  let response = await signedRequest(url, init, session);
  if (response.status === 401) {
    // Another request may have refreshed already.
    if (getAccessToken() === token) await refreshSession();
    if (!unchanged()) throw new SessionChangedError();
    response = await signedRequest(url, init, session);
  }
  if (!unchanged()) throw new SessionChangedError();

  const version = Number(response.headers.get("X-Settings-Version") ?? NaN);
  if (Number.isFinite(version)) watcher?.onSettingsVersion(version);
  if (response.ok) return response;

  const error = await toApiError(response);
  if (error.code === "ORGANISATION_UNAVAILABLE") {
    watcher?.onOrganisationUnavailable(error.message);
  } else if (error.code === "ORGANISATION_MISMATCH") {
    // This tab is behind: take the organisation the session is in now.
    await refreshSession();
    if (!unchanged()) throw new SessionChangedError();
  }
  throw error;
}

async function json<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const session = getSessionState();
  const body = (await response.json()) as T;
  if (!sameIdentity(session, getSessionState())) throw new SessionChangedError();
  return body;
}

export async function apiGet<T>(
  path: string,
  query?: Query,
  signal?: AbortSignal
): Promise<T> {
  return json<T>(
    await request(apiUrl(path, query), { method: "GET", signal: signal ?? null })
  );
}

type Method = "POST" | "PUT" | "PATCH" | "DELETE";

/** Save something. `body` is sent as JSON, or as a form for a FormData. */
export async function apiSend<T>(
  method: Method,
  path: string,
  body?: unknown,
  query?: Query,
  /** Only for a request that saves nothing, such as adding a document up. */
  signal?: AbortSignal
): Promise<T> {
  let init: RequestInit = { method };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) init = jsonInit(method, body);
  return json<T>(
    await request(apiUrl(path, query), { ...init, signal: signal ?? null })
  );
}

export interface ApiFile {
  blob: Blob;
  /** The name the API gives the file, when it gives one. */
  filename: string | undefined;
}

/** A PDF, spreadsheet, image or attachment. */
export async function apiFile(
  path: string,
  query?: Query,
  signal?: AbortSignal
): Promise<ApiFile> {
  const response = await request(apiUrl(path, query), {
    method: "GET",
    signal: signal ?? null,
  });
  return {
    blob: await response.blob(),
    filename: responseFilename(response.headers.get("Content-Disposition")),
  };
}

/** A request that needs no sign-in (signing in, resetting a password). */
export async function apiPublic<T>(path: string, body: unknown): Promise<T> {
  const response = await send(apiUrl(path), jsonInit("POST", body));
  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as T;
}
