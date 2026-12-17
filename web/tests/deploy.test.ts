import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

const read = (path: string) =>
  readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

const { headers } = JSON.parse(read("web/vercel.json")) as {
  headers: { source: string; headers: { key: string; value: string }[] }[];
};
const expected = Object.fromEntries(
  (headers.find(({ source }) => source === "/(.*)")?.headers ?? []).map(
    ({ key, value }) => [key, value]
  )
);

/** The headers a server's file sets to a quoted value. */
const headersIn = (text: string, line: RegExp) =>
  Object.fromEntries(
    Array.from(text.matchAll(line), ([, key = "", value = ""]) => [key, value])
  );

describe("the security headers", () => {
  it("are there to compare with", () => {
    assert.match(expected["Content-Security-Policy"] ?? "", /^default-src 'none'/);
  });

  it("are the same in production, behind nginx", () => {
    const site = read("deploy/nginx-site.conf");
    assert.deepEqual(
      headersIn(site, /^\s*add_header (\S+) "(.*)" always;$/gm),
      expected
    );
  });

  it("are the same in staging, behind LiteSpeed", () => {
    const found = headersIn(
      read("deploy/staging.htaccess"),
      // Those of every answer, not those of some files.
      /^ {2}Header set (\S+) "(.*)"$/gm
    );
    assert.deepEqual(found, expected);
  });
});
