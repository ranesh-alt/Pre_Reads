# Deploy on Render (free plan)

The app runs as a Docker web service. **No secret is in the repo.** Everything below is set in the Render dashboard.

## 1. Create the service
Render → **New → Web Service** → connect GitHub → pick the private repo **preread**.
- Runtime: **Docker** (auto-detected from `Dockerfile`)
- Instance type: **Free**
- Region: **Singapore** (closest to India)
- Health check path: `/healthz`

Or use **New → Blueprint**, which reads `render.yaml` and asks for the secret values.

## 2. Environment variables (Environment tab)
| Key | Required | Value |
|---|---|---|
| `APP_PASSWORD` | **yes** | The team password for the login page. Use a long random one. Changing it signs everyone out. |
| `CLAUDE_CODE_OAUTH_TOKEN` | **yes** | Run `claude setup-token` on your PC (logged in to the Claude Max account) and paste the `sk-ant-oat…` token it prints. Do **not** set `ANTHROPIC_API_KEY`. |
| `APIFY_TOKEN` | **yes** | Apify → Settings → API & Integrations → Personal API token. |

Already set in the Dockerfile (no need to add): `HOST=0.0.0.0`, `PORT=10000` (Render overrides `PORT` automatically), `PREREAD_REQUIRE_LOGIN=1`, `PREREAD_COOKIE_SECURE=1`, `TRUST_PROXY=1`, `DISABLE_AUTOUPDATER=1`, `CLAUDE_BIN`.

Optional: `PREREAD_MAX_PARALLEL` (default 1), and `KNOWLEDGE_B64` (only if you can't use a Secret File).

## 3. Secret File (Environment → Secret Files)
The student roster and past pre-reads hold personal data, so they are not in git. On your PC:
```
.venv\Scripts\python bootstrap.py pack C:/Users/Admin/secrets/knowledge.tgz.b64
```
In Render, add a Secret File with **filename `knowledge.tgz.b64`** and the file's contents. Render mounts it at `/etc/secrets/knowledge.tgz.b64` and the app unpacks it at startup. Re-pack and re-upload whenever the roster changes.

## Free-plan limits
- **Sleeps after 15 minutes idle.** The first visit then takes about 30-60 s to wake up.
- **No persistent disk.** Saved pre-reads, the Excel log and the 30-day company cache are wiped on every redeploy or restart. Download the Word file or copy the sheet row right after each run.
- **512 MB RAM.** One pre-read at a time (the default). If the service runs out of memory during runs, move to the Starter plan ($7/month).
