/**
 * Where to go after signing in. Only a path inside this app is followed;
 * anything else, such as "//evil.example" or "/\evil", becomes `fallback`.
 */
export function safePath(value: unknown, fallback = "/"): string {
  if (typeof value !== "string" || !value.startsWith("/")) return fallback;
  // Browsers drop control characters and read "\" as "/".
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f]/.test(value)) return fallback;
  try {
    const base = "https://app.invalid";
    const url = new URL(value, base);
    if (url.origin !== base) return fallback;
    const path = `${url.pathname}${url.search}${url.hash}`;
    // "/..//evil.example" only turns into "//evil.example" once resolved.
    return path.startsWith("//") ? fallback : path;
  } catch {
    return fallback;
  }
}

/** The organisation a link names (`?org=acme`), if it looks like one. */
export function linkedOrganisation(search: string): string | null {
  const slug = new URLSearchParams(search).get("org");
  return slug && /^[a-z0-9][a-z0-9-]{0,39}$/i.test(slug) ? slug : null;
}
