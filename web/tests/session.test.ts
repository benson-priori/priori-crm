import assert from "node:assert/strict";
import { beforeEach, describe, it } from "node:test";

import { calls, json, on, refusal, reset, stored, token } from "./server.ts";
import { apiGet, apiSend, watchResponses } from "../src/lib/api.ts";
import { ApiError, SessionChangedError } from "../src/lib/errors.ts";
import {
  getAccessToken,
  getSessionState,
  openSession,
  readIdentity,
  refreshSession,
  signOut,
  startSession,
} from "../src/lib/session.ts";

const settled = () => new Promise((done) => setTimeout(done, 5));
const count = (path: string) => calls.filter((c) => c.path === path).length;

async function signIn(user = "u1", organisation = "o1") {
  on("auth/verify-otp", () =>
    json({ access_token: token(user, organisation), refresh_token: null })
  );
  await openSession("auth/verify-otp", {});
}

beforeEach(async () => {
  reset();
  on("auth/logout", () => json({ success: true }));
  signOut();
  await settled();
  calls.length = 0;
});

describe("signing in and out", () => {
  it("keeps the token in memory and stores nothing", async () => {
    await signIn();
    assert.equal(getAccessToken(), token("u1", "o1"));
    assert.deepEqual(getSessionState(), {
      status: "signed-in",
      identity: { userId: "u1", organisationId: "o1" },
    });
    assert.equal(stored.size, 0);
    assert.equal(calls[0]?.headers.get("X-Session-Cookie"), "1");
  });

  it("stays signed out when there is an organisation to choose first", async () => {
    on("auth/verify-otp", () => json({ access_token: null, choice_token: "c" }));
    const result = await openSession<{
      access_token: null;
      choice_token: string;
    }>("auth/verify-otp", {});
    assert.equal(result.choice_token, "c");
    assert.equal(getSessionState().status, "signed-out");
  });

  it("finishes a sign-out the server did not hear about", async () => {
    await signIn();
    on("auth/logout", () => refusal(503));
    signOut();
    await settled();
    assert.equal(getAccessToken(), null);

    // The next visit must not sign back in with the cookie that is left.
    on("auth/logout", () => json({ success: true }));
    on("auth/refresh", () => json({ access_token: token("u1", "o1") }));
    await startSession();
    assert.deepEqual(getSessionState(), { status: "signed-out", chosen: true });
    assert.equal(count("auth/refresh"), 0);
    assert.equal(stored.size, 0);
  });
});

describe("refreshing", () => {
  it("continues the sign-in on load", async () => {
    on("auth/refresh", () => json({ access_token: token("u1", "o1") }));
    await startSession();
    assert.equal(getSessionState().status, "signed-in");
  });

  it("says the server cannot be reached rather than signing out", async () => {
    on("auth/refresh", () => refusal(503));
    await startSession();
    assert.equal(getSessionState().status, "unreachable");
  });

  it("ends the sign-in when the server refuses the cookie", async () => {
    await signIn();
    on("auth/refresh", () => refusal(401));
    assert.equal(await refreshSession(), false);
    assert.deepEqual(getSessionState(), { status: "signed-out", chosen: false });
  });

  it("tries again when another tab refreshed a moment ago", async () => {
    await signIn();
    let tries = 0;
    on("auth/refresh", () =>
      ++tries === 1
        ? refusal(409, "SESSION_REFRESHED")
        : json({ access_token: token("u1", "o1", "new") })
    );
    assert.equal(await refreshSession(), true);
    assert.equal(tries, 2);
  });

  it("does not sign back in when the answer comes after signing out", async () => {
    await signIn();
    let answer: (response: Response) => void = () => undefined;
    on("auth/refresh", () => new Promise((resolve) => (answer = resolve)));
    const refreshed = refreshSession();
    await settled();
    signOut();
    answer(json({ access_token: token("u1", "o1", "late") }));
    assert.equal(await refreshed, false);
    assert.equal(getAccessToken(), null);
    assert.equal(getSessionState().status, "signed-out");
  });
});

describe("requests", () => {
  it("sends the token and the organisation", async () => {
    await signIn();
    on("customers", () => json({ items: [] }));
    await apiGet("customers", { page: 1 });
    const { headers } = calls.at(-1) ?? { headers: new Headers() };
    assert.equal(headers.get("Authorization"), `Bearer ${token("u1", "o1")}`);
    assert.equal(headers.get("X-Organisation-Id"), "o1");
  });

  it("refreshes once for many requests that fail together", async () => {
    await signIn();
    const fresh = token("u1", "o1", "fresh");
    on("auth/refresh", () => json({ access_token: fresh }));
    on("customers", ({ headers }) =>
      headers.get("Authorization") === `Bearer ${fresh}`
        ? json({ ok: true })
        : refusal(401)
    );
    const answers = await Promise.all(
      Array.from({ length: 5 }, () => apiGet("customers"))
    );
    assert.deepEqual(answers, Array(5).fill({ ok: true }));
    assert.equal(count("auth/refresh"), 1);
  });

  it("throws away an answer that arrives after switching organisation", async () => {
    await signIn("u1", "o1");
    let answer: (response: Response) => void = () => undefined;
    on("customers", () => new Promise((resolve) => (answer = resolve)));
    const customers = apiGet("customers");
    await settled();
    await signIn("u1", "o2");
    answer(json({ items: ["of o1"] }));
    await assert.rejects(customers, SessionChangedError);
  });

  it("does not repeat a save in another organisation", async () => {
    await signIn("u1", "o1");
    on("customers", () => refusal(401));
    on("auth/refresh", () => json({ access_token: token("u1", "o2") }));
    await assert.rejects(apiSend("POST", "customers", {}), SessionChangedError);
    assert.equal(count("customers"), 1);
  });

  it("repeats a read when the connection drops, never a save", async () => {
    await signIn();
    let tries = 0;
    on("customers", () => {
      if (++tries === 1) throw new TypeError("Failed to fetch");
      return json({ ok: true });
    });
    assert.deepEqual(await apiGet("customers"), { ok: true });
    tries = 0;
    await assert.rejects(apiSend("POST", "customers", {}), ApiError);
    assert.equal(tries, 1);
  });

  it("makes no request when nobody is signed in", async () => {
    await assert.rejects(apiGet("customers"), SessionChangedError);
    assert.equal(calls.length, 0);
  });

  it("reports a settings change and a suspended organisation", async () => {
    await signIn();
    const seen: unknown[] = [];
    const stop = watchResponses({
      onSettingsVersion: (version) => seen.push(version),
      onOrganisationUnavailable: (message) => seen.push(message),
    });
    on("customers", () => json({}, 200, { "X-Settings-Version": "7" }));
    await apiGet("customers");
    on("customers", () =>
      refusal(403, "ORGANISATION_UNAVAILABLE", "Suspended.")
    );
    await assert.rejects(apiGet("customers"), { message: "Suspended." });
    stop();
    assert.deepEqual(seen, [7, "Suspended."]);
  });
});

it("reads no identity from something that is not a token", () => {
  for (const value of ["", "a.b.c", "x", `h.${btoa("{}")}.s`, `h.${btoa("null")}.s`]) {
    assert.equal(readIdentity(value), null);
  }
});
