# ULTIMATE OMNI — Dashboard Deployment

The dashboard is a single Flask file (`app.py`) with **no build step**. It reads
and writes the omni-coord git bus, and (when exposed) lets you add tasks,
approve destructive commands, and pause/resume agents from anywhere.

## 1. Local / LAN

```bash
cd omni-coord/dashboard
pip install flask
OMNI_COORD=~/.hermes/omni/coord \
OMNI_DASHBOARD_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
  python app.py
# → http://<this-host>:8080
```

The token is **required**. Without `OMNI_DASHBOARD_TOKEN` the dashboard refuses
to start (fail-closed) so it can never run as an open control panel.

## 2. Anywhere access via Cloudflare Tunnel (free, 1 command)

Do NOT open port 8080 directly to the internet — the dashboard is a privileged
control surface (it can dispatch tasks and approve destructive commands). Wrap
it in a Cloudflare Tunnel instead; the tunnel is the only public ingress and it
carries your session token in a header.

```bash
# one-time install of the cloudflared daemon (pick your platform):
#   macOS:        brew install cloudflared
#   Linux:        curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared
#   Windows:      winget install Cloudflare.cloudflared   (or the installer .exe)

# expose the already-running dashboard:
cloudflared tunnel --url http://localhost:8080
# prints a https://<random>.trycloudflare.com URL — share that, not your IP.
```

That single `--url` command gives you a ephemeral `*.trycloudflare.com` HTTPS
endpoint. For a **stable** named tunnel (recommended for 24/7 use):

```bash
cloudflared tunnel login            # browser OAuth, picks your zone
cloudflared tunnel create omni-dash
cloudflared tunnel route dns omni-dash dash.<your-domain>
# run persistently:
cloudflared tunnel run --url http://localhost:8080 omni-dash
```

## 3. SECURITY — the token travels in a header, never in the URL

The dashboard's mutating routes (`POST /api/task`, `/api/approval`,
`/api/agent/<id>/<pause|resume>`) require the token. Two safe ways to send it:

- **Header** (preferred, never logged by Cloudflare): `X-OMNI-Token: <token>`
- **Query string** (convenient for manual curl, but appears in URL logs): `?token=<token>`

```bash
# dispatch a task (header form):
curl -X POST https://dash.<your-domain>/api/task \
  -H "X-OMNI-Token: $OMNI_DASHBOARD_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Build a Flask API","priority":2}'
```

**Hardening notes**
- The tunnel URL itself is not secret — anyone with the URL can *view* the
  dashboard (GET routes are read-only and intentionally open), but they **cannot
  mutate anything** without the token. Treat the token like a password.
- Prefer the `X-OMNI-Token` header over `?token=` so the secret never lands in
  Cloudflare/edge access logs or your shell history.
- Rotate the token by restarting `app.py` with a new `OMNI_DASHBOARD_TOKEN`.
- If you must expose 8080 directly (e.g. behind your own reverse proxy + SSO),
  keep it off `0.0.0.0:8080` publicly and put auth in front — the dashboard's
  token is a single shared secret, not per-user auth.
- Destructive commands a worker wants to run still gate to **you** via the
  Approvals table / Telegram; the dashboard only *relays* your approve/deny.

## 4. Oracle Cloud Always-Free (optional, for a permanent public host)

A free `VM.Standard.A1.Flex` (4 ARM cores, 24 GB RAM) or `VM.Standard.E2.Micro`
(AMD, 1 GB) on Oracle's Always-Free tier can host the dashboard 24/7. The
one-command path:

```bash
# on a fresh Oracle Linux 8/9 Always-Free instance:
curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/dashboard/deploy_oracle.sh | bash
```

`deploy_oracle.sh` (committed alongside this file) installs `python3` + `flask`,
writes a systemd unit that runs `app.py` with a generated token, and prints the
`cloudflared tunnel --url http://localhost:8080` command to expose it safely.
See `deploy_oracle.sh` for the full script.
