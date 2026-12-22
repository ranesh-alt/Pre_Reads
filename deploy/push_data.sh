#!/usr/bin/env bash
# Run from your PC (git-bash) to copy PRIVATE data to the server. Never goes through GitHub.
#   bash deploy/push_data.sh <server-ip> [ssh-key]
# Note: settings.json is tracked in git; if you change it locally and push it here, `git pull` on the server
# will refuse to overwrite it. Commit settings changes instead, or `git checkout settings.json` before pulling.
set -euo pipefail
IP="${1:?usage: bash deploy/push_data.sh <server-ip> [ssh-key]}"
KEY="${2:-C:/Users/Admin/secrets/oracle_preread}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new)
DEST="ubuntu@$IP"

echo "== knowledge base, student roster, settings, company dossiers"
DOSSIERS=$(cd "$HERE" && ls cache/dossier_*.json 2>/dev/null || true)
# shellcheck disable=SC2086  # dossier names have no spaces (slugified)
tar -C "$HERE" -czf - knowledge "data/C4_ ToF - Original.xlsx" settings.json $DOSSIERS \
  | "${SSH[@]}" "$DEST" "umask 077 && mkdir -p preread && tar -C preread --no-same-owner --no-same-permissions -xzf -"
echo "== Apify token"
# umask 077 so the token file is never readable by others, not even for a moment
"${SSH[@]}" "$DEST" "umask 077 && mkdir -p secrets && chmod 700 secrets && cat > secrets/apify_token.txt && chmod 600 secrets/apify_token.txt" \
  < "C:/Users/Admin/secrets/apify_token.txt"
echo "done. On the server: sudo systemctl restart preread"
