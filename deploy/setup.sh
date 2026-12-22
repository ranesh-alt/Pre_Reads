#!/usr/bin/env bash
# Setup (and safe re-run / update) of the pre-read site on an Oracle Cloud Ubuntu 22.04/24.04 VM
# (Ampere A1 arm64 or x86). Run as the default 'ubuntu' user:   bash setup.sh preread.mesaschool.co
# Idempotent: every step checks before it changes anything, so re-running it is how you apply updates.
set -euo pipefail
DOMAIN="${1:?usage: bash setup.sh <domain, e.g. preread.mesaschool.co>}"
APP=/home/ubuntu/preread
REPO=https://github.com/ranesh-alt/Pre_Reads.git
ENVF=/etc/preread.env
export DEBIAN_FRONTEND=noninteractive
[ "$(id -un)" = ubuntu ] || { echo "Run this as the 'ubuntu' user (not root)."; exit 1; }
case "$DOMAIN" in *[!A-Za-z0-9.-]*|"") echo "Bad domain: $DOMAIN"; exit 1;; esac

echo "== 1/8 system packages"
# iptables-persistent provides the plugin netfilter-persistent needs to actually save iptables rules;
# preseed its questions so apt does not stop at an interactive prompt.
echo "iptables-persistent iptables-persistent/autosave_v4 boolean true" | sudo debconf-set-selections
echo "iptables-persistent iptables-persistent/autosave_v6 boolean true" | sudo debconf-set-selections
sudo apt-get update -y
sudo -E apt-get install -y python3-venv python3-pip git curl gnupg debian-keyring debian-archive-keyring \
  apt-transport-https iptables-persistent netfilter-persistent unattended-upgrades

echo "== 2/8 firewall (Oracle Ubuntu images REJECT everything but ssh in iptables)"
# Insert ACCEPT rules just before the first REJECT/DROP rule (on Oracle images that is the
# 'REJECT ... icmp-host-prohibited' rule, usually line 6, but don't assume the number).
for p in 80 443; do
  if sudo iptables -C INPUT -p tcp --dport "$p" -m state --state NEW -j ACCEPT 2>/dev/null; then
    echo "   port $p already open"; continue
  fi
  n=$(sudo iptables -L INPUT --line-numbers -n | awk '$2=="REJECT" || $2=="DROP" {print $1; exit}')
  if [ -n "$n" ]; then
    sudo iptables -I INPUT "$n" -p tcp --dport "$p" -m state --state NEW -j ACCEPT
  else
    sudo iptables -A INPUT -p tcp --dport "$p" -m state --state NEW -j ACCEPT
  fi
done
sudo netfilter-persistent save

echo "== 3/8 Caddy (HTTPS reverse proxy, automatic Let's Encrypt certificate)"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y && sudo -E apt-get install -y caddy
fi
# Caddy (v2.5+) does not trust client-sent X-Forwarded-* headers by default: it overwrites them with the
# real client address, which the app's login throttle relies on. Do not add trusted_proxies here.
TMPCF=$(mktemp)
cat >"$TMPCF" <<EOF
$DOMAIN {
    encode gzip
    request_body {
        max_size 1MB
    }
    reverse_proxy 127.0.0.1:8770
    header {
        Strict-Transport-Security "max-age=31536000"
        X-Content-Type-Options nosniff
        X-Frame-Options DENY
        Referrer-Policy same-origin
        Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=()"
        Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        Cache-Control "no-store"
        -Server
    }
    log    # access log -> journalctl -u caddy
}
EOF
sudo caddy validate --config "$TMPCF" --adapter caddyfile >/dev/null
sudo install -m 644 "$TMPCF" /etc/caddy/Caddyfile && rm -f "$TMPCF"
sudo systemctl enable --now caddy
sudo systemctl reload caddy || sudo systemctl restart caddy

echo "== 4/8 code"
if [ -d "$APP/.git" ]; then git -C "$APP" pull --ff-only; else git clone "$REPO" "$APP"; fi
[ -x "$APP/.venv/bin/python" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
mkdir -p "$APP/data" "$APP/knowledge" "$APP/cache" "$APP/output" "$APP/work" /home/ubuntu/secrets
# personal data and secrets: owner-only
chmod 700 "$APP/data" "$APP/knowledge" "$APP/cache" "$APP/output" "$APP/work" /home/ubuntu/secrets
[ -f "$APP/data/users.json" ] && chmod 600 "$APP/data/users.json"
[ -f /home/ubuntu/secrets/apify_token.txt ] && chmod 600 /home/ubuntu/secrets/apify_token.txt

echo "== 5/8 Claude Code (native installer -> ~/.local/bin/claude, arm64 supported)"
if [ ! -x /home/ubuntu/.local/bin/claude ]; then curl -fsSL https://claude.ai/install.sh | bash; fi
/home/ubuntu/.local/bin/claude --version || { echo "Claude Code install failed"; exit 1; }
[ -f /home/ubuntu/.claude.json ] || echo '{"hasCompletedOnboarding": true}' > /home/ubuntu/.claude.json
chmod 600 /home/ubuntu/.claude.json

echo "== 6/8 service config ($ENVF holds the Claude token: root-only, never in git)"
[ -f "$ENVF" ] || sudo install -m 600 -o root -g root /dev/null "$ENVF"
sudo chown root:root "$ENVF" && sudo chmod 600 "$ENVF"
ensure_env() { sudo grep -q "^$1=" "$ENVF" || echo "$1=$2" | sudo tee -a "$ENVF" >/dev/null; }
ensure_env HOST 127.0.0.1
ensure_env PORT 8770
ensure_env APIFY_TOKEN_FILE /home/ubuntu/secrets/apify_token.txt
ensure_env CLAUDE_BIN /home/ubuntu/.local/bin/claude
ensure_env PREREAD_REQUIRE_LOGIN 1
ensure_env PREREAD_COOKIE_SECURE 1
ensure_env CLAUDE_CODE_OAUTH_TOKEN PASTE_TOKEN_FROM_claude_setup-token
if sudo grep -qE '^HOST=' "$ENVF" && ! sudo grep -qE '^HOST=(127\.0\.0\.1|localhost)$' "$ENVF"; then
  echo "WARNING: HOST in $ENVF is not 127.0.0.1 - the app would be reachable without Caddy/HTTPS."
fi

echo "== 7/8 systemd unit (hardened; see deploy/preread.service)"
sudo install -m 644 "$APP/deploy/preread.service" /etc/systemd/system/preread.service
sudo systemd-analyze verify /etc/systemd/system/preread.service || true
sudo systemctl daemon-reload
sudo systemctl enable preread
sudo systemctl try-restart preread   # picks up code/unit changes if it is already running

echo "== 8/8 done"
cat <<EOF
Next (first install only):
  1. From the PC:   bash deploy/push_data.sh <server-ip>
  2. Claude token:  claude setup-token   (approve in the browser), then  sudoedit $ENVF
  3. Users:         cd $APP && .venv/bin/python server.py adduser you@mesaschool.co
  4. Start + test:  sudo systemctl restart preread && bash $APP/deploy/check.sh $DOMAIN
Also in the Oracle console: Instance -> Instance metadata service -> "Require authorization header"
(disables legacy IMDSv1), so a server-side request forgery can't read instance credentials.
EOF
