# ADR-0023: The refresh token can live in an httpOnly cookie

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, Engineering
- **Related:** ADR-0004 (authentication), ADR-0015 (organisations)

## Context
The old web app keeps the refresh token in localStorage when "Remember me" is ticked, so any script that runs on the page can copy a sign-in that lasts up to seven days. The redesigned app may not do that, and people still want to stay signed in.

## Decision
A client that sends `X-Session-Cookie: 1` gets its refresh token in an httpOnly cookie and never in a response body. `remember_me` at sign-in decides whether the cookie outlives the browser. Clients that do not send the header work as before, so the old frontend is untouched.

## What it does today
- `api/app/modules/auth/session_cookie.py` reads, writes and clears the cookie for verify-otp, select-organisation, switch-organisation, refresh and logout.
- The cookie is `__Host-priori_session` with `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/` and no `Domain`. In development and tests it is `priori_session` without `Secure`, because those run over HTTP.
- `remember_me` is recorded in the token, so a rotated cookie is of the same kind. A remembered cookie lasts as long as its token.

## Business logic & rules
- **The web app must be on the API's own origin.** Production, staging and Veripay all are. In development the Vite proxy does it.
- **The header is the CSRF guard.** It is left out of `CORS_ALLOW_HEADERS` on purpose: a browser then refuses to send it from another origin, including a sibling subdomain that `SameSite` would let through. Do not add it.
- **A cookie spent in the last 10 seconds is refused with 409 `SESSION_REFRESHED`, not treated as theft.** Two tabs, or a reload that cut off the response, would otherwise end the person's sessions on every device. Nothing is issued for it. After 10 seconds, or for a token in a body, reuse still ends every session.
- A refused cookie is removed with the 401, so it is not presented again later.
- The organisation's session limits still apply: staying signed in never outlasts them.

## Consequences
- (+) A script on the page cannot read the long-lived token.
- (+) All tabs share one sign-in without sharing tokens between them.
- (−) A script on the page can still act while the page is open, with the 30-minute access token. The content security policy of the web app is the defence there.
- (−) A stolen token replayed within 10 seconds of a refresh is refused but raises no alarm.

## Improvements
- Remove refresh tokens from request and response bodies once the old frontend is gone.

## Resilience & <1s response rules
- No new table and no extra query. The 10-second record uses the existing token denylist.
