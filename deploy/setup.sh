#!/usr/bin/env bash
# One-time setup of the pre-read site on an Oracle Cloud Ubuntu 22.04/24.04 VM (Ampere A1 / arm64 or x86).
# Run as the default 'ubuntu' user:   bash setup.sh preread.mesaschool.co
set -euo pipefail
DOMAIN="${1:?usage: bash setup.sh <domain, e.g. preread.mesaschool.co>}"
APP=/home/ubuntu/preread
REPO=https://github.com/ranesh-alt/Pre_Reads.git

echo "== 1/7 system packages"
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip git curl debian-keyring debian-archive-keyring apt-transport-https netfilter-persistent

echo "== 2/7 firewall (Oracle Ubuntu images block 80/443 in iptables by default)"
for p in 80 443; do
  sudo iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null || \
  sudo iptables -I INPUT 6 -p tcp --dport $p -m state --state NEW -j ACCEPT
done
sudo netfilter-persistent save

echo "== 3/7 Caddy (HTTPS reverse proxy, automatic Let's Encrypt certificate)"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y && sudo apt-get install -y caddy
fi
sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$DOMAIN {
    encode gzip
    reverse_proxy 127.0.0.1:8770
    header {
        Strict-Transport-Security "max-age=31536000"
        X-Content-Type-Options nosniff
        Referrer-Policy same-origin
    }
}
EOF
sudo systemctl reload caddy || sudo systemctl restart caddy

echo "== 4/7 code"
if [ -d "$APP/.git" ]; then git -C "$APP" pull --ff-only; else git clone "$REPO" "$APP"; fi
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
mkdir -p "$APP/data" "$APP/knowledge" "$APP/cache" "$APP/output" /home/ubuntu/secrets
chmod 700 /home/ubuntu/secrets

echo "== 5/7 Claude Code"
if [ ! -x /home/ubuntu/.local/bin/claude ]; then curl -fsSL https://claude.ai/install.sh | bash; fi
[ -f /home/ubuntu/.claude.json ] || echo '{"hasCompletedOnboarding": true}' > /home/ubuntu/.claude.json

echo "== 6/7 service config (/etc/preread.env holds the Claude token; never commit it)"
if [ ! -f /etc/preread.env ]; then
  sudo tee /etc/preread.env >/dev/null <<EOF
HOST=127.0.0.1
PORT=8770
APIFY_TOKEN_FILE=/home/ubuntu/secrets/apify_token.txt
CLAUDE_BIN=/home/ubuntu/.local/bin/claude
CLAUDE_CODE_OAUTH_TOKEN=PASTE_TOKEN_FROM_claude_setup-token
EOF
  sudo chmod 600 /etc/preread.env
fi
sudo cp "$APP/deploy/preread.service" /etc/systemd/system/preread.service
sudo systemctl daemon-reload
sudo systemctl enable preread

echo "== 7/7 done"
echo "Next: copy data with deploy/push_data.sh (from your PC), put the Claude token in /etc/preread.env,"
echo "add users:  cd $APP && .venv/bin/python server.py adduser you@mesaschool.co"
echo "then:       sudo systemctl restart preread && bash $APP/deploy/check.sh $DOMAIN"
