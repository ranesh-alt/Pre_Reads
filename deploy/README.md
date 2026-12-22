# Hosting on Oracle Cloud (Always Free)

## 1. You: create the server (about 15 minutes)
1. Sign up at **cloud.oracle.com** (Free Tier). It needs a card for identity, and nothing is charged.
   - Pick a **home region near India** (Mumbai or Hyderabad). Always Free resources only exist in your home region, and you can't change it later.
2. Recommended: **Upgrade to Pay As You Go** (Billing → Upgrade). It still costs $0 for Always Free resources, and it stops Oracle reclaiming "idle" free servers. Then set a **budget alert of $1** (Billing → Budgets).
3. **Compute → Instances → Create instance:**
   - Image: **Ubuntu 24.04** (or 22.04)
   - Shape: **Ampere → VM.Standard.A1.Flex, 2 OCPU, 12 GB** (Always Free). If it says "out of capacity", try 1 OCPU / 6 GB or another availability domain.
   - Networking: keep the defaults (new VCN, **public IPv4 address**)
   - SSH keys: **Paste public key** with the key Hermes gave you (`secrets\oracle_preread.pub`)
4. **Open ports 80 and 443:** go to the instance → Subnet → Security List → Add Ingress Rules, with source `0.0.0.0/0`, TCP, destination ports **80** and **443**.
5. **Block legacy metadata:** instance → Edit → Instance metadata service → **Require authorization header** (turns off IMDSv1, so a forged request from the app can't read instance credentials).
6. Send Hermes the instance's **public IP address**.

## 2. You: DNS
Where `mesaschool.co` is managed, add an **A record**: name `preread` → value = the public IP.

## 3. Hermes does the rest
```bash
ssh -i C:/Users/Admin/secrets/oracle_preread ubuntu@<IP>
curl -fsSL https://raw.githubusercontent.com/ranesh-alt/Pre_Reads/main/deploy/setup.sh -o setup.sh && bash setup.sh preread.mesaschool.co
# from the PC: copy private data (never via GitHub)
bash deploy/push_data.sh <IP>
# Claude login: `claude setup-token` (you approve in the browser) -> `sudoedit /etc/preread.env` (root-only, mode 600)
.venv/bin/python server.py adduser <email>     # one account per KAM
sudo systemctl restart preread && bash deploy/check.sh preread.mesaschool.co
```

## Security model (what setup.sh gives you)
- Caddy terminates HTTPS, adds HSTS/CSP/no-frame/no-store headers, caps request bodies at 1 MB and overwrites any client-sent `X-Forwarded-For` (the login throttle relies on that).
- The app listens on 127.0.0.1 only. `PREREAD_REQUIRE_LOGIN=1` makes it fail closed: if `data/users.json` is missing or broken nobody gets in (instead of everybody). Session cookies are always `Secure`.
- `deluser` / re-running `adduser` (password reset) signs that person out of the running server immediately.
- systemd sandbox (`deploy/preread.service`): read-only system dirs, private /tmp, no privilege escalation, and **no network access to 169.254.169.254 or private ranges** for the app, its page fetcher and Claude Code.
- `bash deploy/check.sh <domain>` verifies all of the above; it exits non-zero on any FAIL.

## Day to day
- Update code: `cd ~/preread && git pull && sudo systemctl restart preread` (or re-run `bash deploy/setup.sh <domain>`: it is idempotent and also re-applies the unit and Caddyfile)
- New student roster: run `build_knowledge.py` on the PC, then `bash deploy/push_data.sh <IP>`
- Logs: `journalctl -u preread -f`
- Users: `server.py adduser / deluser / users`
