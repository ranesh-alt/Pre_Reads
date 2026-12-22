#!/usr/bin/env bash
# Health check, run on the server:  bash deploy/check.sh preread.mesaschool.co
set -uo pipefail
DOMAIN="${1:-}"
ok(){ echo "  OK   $1"; }; bad(){ echo "  FAIL $1"; FAILED=1; }
FAILED=0
echo "== service";  systemctl is-active --quiet preread && ok "preread service running" || bad "preread service (journalctl -u preread -n 50)"
echo "== app";      curl -fsS http://127.0.0.1:8770/healthz >/dev/null && ok "app answers on 127.0.0.1:8770" || bad "app not answering"
echo "== data";     for f in knowledge/students.json knowledge/standard_blocks.json data/users.json; do [ -s "/home/ubuntu/preread/$f" ] && ok "$f" || bad "$f missing (push_data.sh / adduser)"; done
echo "== apify";    [ -s /home/ubuntu/secrets/apify_token.txt ] && ok "apify token present" || bad "apify token missing"
echo "== claude"
TOKEN=$(sudo grep -E '^CLAUDE_CODE_OAUTH_TOKEN=' /etc/preread.env | cut -d= -f2-)
if [ -z "$TOKEN" ] || [ "$TOKEN" = "PASTE_TOKEN_FROM_claude_setup-token" ]; then bad "Claude token not set in /etc/preread.env"
else
  OUT=$(CLAUDE_CODE_OAUTH_TOKEN="$TOKEN" timeout 120 /home/ubuntu/.local/bin/claude -p "Reply with the single word READY" --output-format json 2>&1)
  echo "$OUT" | grep -q READY && ok "Claude Code answers (Max plan login works)" || bad "Claude Code: $(echo "$OUT" | tail -c 300)"
fi
if [ -n "$DOMAIN" ]; then
  echo "== https"; curl -fsS -o /dev/null "https://$DOMAIN/healthz" && ok "https://$DOMAIN reachable with a valid certificate" || bad "https://$DOMAIN (DNS record? ports 80/443 open in the Oracle security list?)"
fi
[ $FAILED = 0 ] && echo "ALL GOOD" || echo "Some checks failed (see above)."
