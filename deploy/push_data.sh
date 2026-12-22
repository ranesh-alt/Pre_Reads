#!/usr/bin/env bash
# Run from your PC (git-bash) to copy PRIVATE data to the server. Never goes through GitHub.
#   bash deploy/push_data.sh <server-ip> [ssh-key]
set -euo pipefail
IP="${1:?usage: bash deploy/push_data.sh <server-ip> [ssh-key]}"
KEY="${2:-C:/Users/Admin/secrets/oracle_preread}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new"
DEST=ubuntu@$IP

echo "== knowledge base, student roster, settings, company dossiers"
tar -C "$HERE" -czf - knowledge data/"C4_ ToF - Original.xlsx" settings.json $(cd "$HERE" && ls cache/dossier_*.json 2>/dev/null) \
  | $SSH $DEST "mkdir -p preread && tar -C preread -xzf -"
echo "== Apify token"
$SSH $DEST "mkdir -p secrets && chmod 700 secrets && cat > secrets/apify_token.txt && chmod 600 secrets/apify_token.txt" < "C:/Users/Admin/secrets/apify_token.txt"
echo "done. On the server: sudo systemctl restart preread"
