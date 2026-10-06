# Runbook: create an organisation as the platform operator

Audience: the platform operator. Related: ADR-0015, ADR-0011,
`platform-operator.md` (how to get the operator account).

Organisations are created only by the platform operator; there is no
self-registration.

## Steps

1. Sign in as the operator (login, then email OTP). The operator has no
   organisation, so the sign-in returns tokens with no `org` claim.
2. Create the organisation and invite its first admin:

   ```
   POST /api/v1/platform/owners
   {
     "name": "Veripay Ltd",
     "slug": "veripay",
     "adminEmail": "boss@veripay.co.ke",
     "adminFirstName": "Wanjiru",
     "adminLastName": "Kamau"
   }
   ```

   - `slug`: 2 to 40 lower-case letters, digits and hyphens, starting and ending
     with a letter or digit. It is unique and appears in links (`?org=<slug>`).
     A taken slug is 409.
   - The response is 201 with the organisation (`status: active`, one member).
3. The admin gets an invitation email (a set-password link valid 7 days, or a
   plain sign-in link when the address already has an account, in which case
   they just gain a membership). Their membership is `invited` until they accept.
4. Optional: grant or revoke toggleable modules with
   `PATCH /platform/owners/{id}/modules/{module_key}`.

## Later changes

- Rename, re-slug, suspend or reactivate: `PATCH /platform/owners/{id}` with
  `name`, `slug` or `status` (`active` | `suspended`). A suspended
  organisation refuses its members at their next request (403
  `ORGANISATION_UNAVAILABLE`), drops out of switchers, and is skipped by
  scheduled jobs.
- Audit trail: `GET /platform/audit?organisationId=<id>` (entries such as
  `organisation.suspended`).
- List: `GET /platform/owners`.

## Notes

- The operator cannot read business records: business endpoints and
  `/me/context` answer 403 `NO_ORGANISATION` for an account with no organisation.
- A new organisation starts with default settings; its admin changes them
  under Settings (ADR-0016). Numbering starts at 0001 per organisation.
