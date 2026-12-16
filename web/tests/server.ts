/** A stand-in for the API: answers `fetch` and remembers what was asked. */
export interface Call {
  path: string;
  method: string;
  headers: Headers;
  body: unknown;
}

type Answer = Response | Promise<Response>;

export const calls: Call[] = [];
const handlers = new Map<string, (call: Call) => Answer>();

/** Answer `path` (below /api/v1/, without the query) with `handler`. */
export function on(path: string, handler: (call: Call) => Answer): void {
  handlers.set(path, handler);
}

export function reset(): void {
  calls.length = 0;
  handlers.clear();
}

export const json = (
  body: unknown,
  status = 200,
  headers: Record<string, string> = {}
) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });

export const refusal = (status: number, error_code = "", error = "No.") =>
  json({ success: false, error, error_code }, status);

/** An access token as the API makes it. Only its middle part is read. */
export function token(user: string, organisation?: string, salt = ""): string {
  const claims = { sub: user, salt, ...(organisation && { org: organisation }) };
  return `h.${Buffer.from(JSON.stringify(claims)).toString("base64url")}.s`;
}

globalThis.fetch = async (input, init = {}) => {
  const path = String(input).replace("/api/v1/", "").split("?")[0] ?? "";
  init.signal?.throwIfAborted();
  const call: Call = {
    path,
    method: init.method ?? "GET",
    headers: new Headers(init.headers),
    body: typeof init.body === "string" ? JSON.parse(init.body) : init.body,
  };
  calls.push(call);
  const handler = handlers.get(path);
  if (!handler) throw new TypeError("Failed to fetch");
  return handler(call);
};

const stored = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
    removeItem: (key: string) => stored.delete(key),
  },
});
export { stored };
