#!/usr/bin/env bash
# Serve a build of web/ with nginx-site.conf and check what a browser gets:
# the page, its security headers, what is cached, and what is missing.
#
#   bash deploy/nginx_site_check.sh web/dist
#
# For CI (web-ci.yml), on a machine with nginx. Nothing of the machine's own
# nginx is read or changed.

set -euo pipefail

DIST="$(cd -- "${1:?usage: nginx_site_check.sh <folder of the build>}" && pwd)"
SITE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/nginx-site.conf"
PORT="${PORT:-8089}"
URL="http://127.0.0.1:$PORT"
WORK="$(mktemp -d)"
NGINX="$(command -v nginx || echo /usr/sbin/nginx)"

nginx_do() { "$NGINX" -p "$WORK" -c "$WORK/nginx.conf" -e "$WORK/error.log" "$@"; }
# shellcheck disable=SC2329 # the trap below calls it
stop() {
  nginx_do -s stop 2>/dev/null || true
  rm -rf "$WORK"
}
trap stop EXIT

# The committed site, with only its folder and its port changed.
sed -e "s#root /srv/priori/current/frontend/dist;#root $DIST;#" \
  -e "s#listen 80;#listen 127.0.0.1:$PORT;#" \
  -e '/listen \[::\]:80;/d' "$SITE" >"$WORK/site.conf"
grep -q "root $DIST;" "$WORK/site.conf" || {
  echo "the root of nginx-site.conf moved: update this check" >&2
  exit 1
}
cat >"$WORK/nginx.conf" <<CONF
pid $WORK/nginx.pid;
events {}
http {
  include /etc/nginx/mime.types;
  access_log off;
  client_body_temp_path $WORK/body;
  proxy_temp_path $WORK/proxy;
  fastcgi_temp_path $WORK/fastcgi;
  uwsgi_temp_path $WORK/uwsgi;
  scgi_temp_path $WORK/scgi;
  include $WORK/site.conf;
}
CONF
nginx_do -t
nginx_do

failed=0
# expect <path> <status> <regular expression for a header line>...
expect() {
  local path="$1" status="$2" got wanted
  shift 2
  got="$(curl -sS -o /dev/null -D - "$URL$path" | tr -d '\r')"
  for wanted in "^HTTP/1.1 $status " "$@"; do
    if grep -qiE "$wanted" <<<"$got"; then continue; fi
    echo "GET $path: no line matches \"$wanted\" in:" >&2
    echo "$got" >&2
    failed=1
  done
}

policy="^content-security-policy: default-src 'none'; script-src 'self';"
page="^content-type: text/html"
script="$(cd "$DIST" && find assets -name '*.js' | head -n 1)"

expect / 200 "$page" "$policy" "^cache-control: no-cache"
expect /invoices/new 200 "$page" "$policy" "^cache-control: no-cache"
expect "/$script" 200 "^content-type: .*javascript" "$policy" \
  "^x-content-type-options: nosniff" "^cache-control: max-age=31536000"
expect /assets/of-an-earlier-release.js 404 "$policy"

[ "$failed" -eq 0 ] && echo "nginx serves the app as it should"
exit "$failed"
