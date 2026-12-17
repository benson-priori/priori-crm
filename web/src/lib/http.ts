/**
 * One request to the API. The only file that calls `fetch`.
 *
 * The app is served from the API's own origin (ADR-0023), so the address is
 * fixed and no request can be pointed at another server.
 */
import { ApiError } from "./errors.ts";
import { queryText, type Query } from "./query.ts";

const API_ROOT = "/api/v1/";

/** A list is sent by repeating its key; empty values are left out. */
export const apiUrl = (path: string, query?: Query): string =>
  `${API_ROOT}${path.replace(/^\/+/, "")}${queryText(query)}`;

export function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export async function send(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, { ...init, credentials: "same-origin" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      "We can't reach the server. Check your connection and try again.",
      0
    );
  }
}
