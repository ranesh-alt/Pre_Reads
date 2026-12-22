#!/usr/bin/env bash
# Health + security check, run on the server:  bash deploy/check.sh preread.mesaschool.co
# Never prints secrets (the Claude token is only passed through the environment).
set -uo pipefail
DOMAIN="${1:-}"
APP=/home/ubuntu/preread
ENVF=/etc/preread.env
ok(){ echo "  OK   $1"; }; bad(){ echo "  FAIL $1"; FAILED=1; }; warn(){ echo "  WARN $1"; }
FAILED=0
perm(){ stat -c '%a' "$1" 2>/dev/null || sudo stat -c '%a' "$1" 2>/dev/null; }

echo "== service";  systemctl is-active --quiet preread && ok "preread service running" || bad "preread service (journalctl -u preread -n 50)"
echo "== app";      curl -fsS http://127.0.0.1:8770/healthz >/dev/null && ok "app answers on 127.0.0.1:8770" || bad "app not answering"
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8770/)
[ "$code" = 303 ] && ok "login enforced (GET / -> 303 /login)" || bad "GET / returned $code without a session: login is NOT enforced"
echo "== data";     for f in knowledge/students.json knowledge/standard_blocks.json data/users.json; do [ -s "$APP/$f" ] && ok "$f" || bad "$f missing (push_data.sh / adduser)"; done
echo "== secrets"
[ -s /home/ubuntu/secrets/apify_token.txt ] && ok "apify token present" || bad "apify token missing"
for f in /home/ubuntu/secrets/apify_token.txt "$APP/data/users.json" "$ENVF"; do
  p=$(perm "$f"); [ -z "$p" ] && continue
  [ "$p" = 600 ] && ok "$f mode 600" || bad "$f mode $p (want 600: chmod 600 $f)"
done
[ "$(sudo stat -c '%U' "$ENVF" 2>/dev/null)" = root ] && ok "$ENVF owned by root" || bad "$ENVF not owned by root"
sudo grep -q '^PREREAD_REQUIRE_LOGIN=1' "$ENVF" || systemctl show preread -p Environment | grep -q PREREAD_REQUIRE_LOGIN=1 \
  && ok "PREREAD_REQUIRE_LOGIN=1 (fail-closed login)" || bad "PREREAD_REQUIRE_LOGIN=1 not set"
git -C "$APP" ls-files --error-unmatch data/users.json >/dev/null 2>&1 && bad "data/users.json is tracked by git!" || ok "no user data tracked by git"
echo "== firewall"
for p in 80 443; do sudo iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null && ok "iptables allows $p" || bad "iptables rule for $p missing (re-run setup.sh)"; done
ss -ltnH 'sport = :8770' | grep -qv '127.0.0.1:8770' && bad "app listens on a non-loopback address" || ok "app bound to 127.0.0.1 only"
echo "== hardening"
score=$(systemd-analyze security preread 2>/dev/null | tail -1)
[ -n "$score" ] && ok "systemd: $score" || warn "systemd-analyze security not available"
systemctl show preread -p IPAddressDeny | grep -q 169.254 && ok "service blocked from 169.254.169.254 (cloud metadata)" || bad "IPAddressDeny missing (reinstall deploy/preread.service)"
echo "== claude"
TOKEN=$(sudo grep -E '^CLAUDE_CODE_OAUTH_TOKEN=' "$ENVF" | cut -d= -f2-)
if [ -z "$TOKEN" ] || [ "$TOKEN" = "PASTE_TOKEN_FROM_claude_setup-token" ]; then bad "Claude token not set in $ENVF"
else
  OUT=$(CLAUDE_CODE_OAUTH_TOKEN="$TOKEN" timeout 120 /home/ubuntu/.local/bin/claude -p "Reply with the single word READY" --output-format json 2>&1)
  echo "$OUT" | grep -q READY && ok "Claude Code answers (Max plan login works)" || bad "Claude Code: $(echo "$OUT" | tail -c 300 | sed "s/$TOKEN/***/g")"
fi
unset TOKEN
if [ -n "$DOMAIN" ]; then
  echo "== https"
  curl -fsS -o /dev/null "https://$DOMAIN/healthz" && ok "https://$DOMAIN reachable with a valid certificate" || bad "https://$DOMAIN (DNS record? ports 80/443 open in the Oracle security list?)"
  H=$(curl -sS -D - -o /dev/null "https://$DOMAIN/login")
  for h in strict-transport-security content-security-policy x-content-type-options x-frame-options; do
    echo "$H" | grep -qi "^$h:" && ok "header $h" || bad "header $h missing (Caddyfile)"
  done
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://$DOMAIN/")
  [ "$code" = 308 ] || [ "$code" = 301 ] && ok "http -> https redirect" || warn "http://$DOMAIN returned $code"
fi
[ $FAILED = 0 ] && echo "ALL GOOD" || { echo "Some checks failed (see above)."; exit 1; }
