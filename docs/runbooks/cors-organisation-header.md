# Runbook: the `X-Organisation-Id` header and CORS

Audience: whoever deploys the API. Related: ADR-0015.

The web app sends `X-Organisation-Id` on every API call so a stale tab cannot
write into the wrong organisation (a mismatch with the token is 409
`ORGANISATION_MISMATCH`). The header makes every cross-origin request
preflighted, so the API must allow it.

## Default

`CORS_ALLOW_HEADERS` in `api/app/lib/config.py` now defaults to
`Authorization,Content-Type,X-Request-ID,X-Internal-Secret,X-Organisation-Id`.
Nothing is needed where the default is used.

## Action for existing production and staging environments

Any `.env` (or host environment) that **overrides `CORS_ALLOW_HEADERS` must add
`X-Organisation-Id`**, or every cross-origin call fails its preflight. No
template in this repository sets the variable; check the real environment files
on each host:

```shell
grep CORS_ALLOW_HEADERS /path/to/.env
```

If it prints a line, append `,X-Organisation-Id`, then restart the API.

## Not affected

A same-origin deployment (the web app and the API behind one hostname, as the
staging setup in `docs/operations/deployment.md`) sends no preflight. Cross-origin
setups (a separate frontend host, Vercel previews matched by `CORS_ORIGIN_REGEX`)
are affected.

## Verify

```shell
curl -i -X OPTIONS https://<api>/api/v1/vendors \
  -H 'Origin: https://<allowed origin>' \
  -H 'Access-Control-Request-Method: GET' \
  -H 'Access-Control-Request-Headers: authorization,x-organisation-id'
```

Expect 200 and `access-control-allow-headers` listing `x-organisation-id`.
`tests/test_tenancy_sweep.py` covers this for the default configuration.
