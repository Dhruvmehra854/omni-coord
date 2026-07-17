# ULTIMATE OMNI — Dashboard Deploy

The control dashboard (`app.py`) serves on `http://0.0.0.0:8080` and is
**token-gated**: every mutating route (add task, approve/deny, pause/resume)
requires `OMNI_DASHBOARD_TOKEN` in the `X-OMNI-Token` header or `?token=`.
Read-only routes stay open so you can view status without the token.

This doc covers the two ways to make the dashboard reachable from anywhere:
a free **Cloudflare Tunnel** (recommended) and a bare port-forward (not advised).

## 0. Prereqs

```bash
cd omni-coord/dashboard
pip install flask
# a long random token — generate once and keep it secret
export OMNI_DASHBOARD_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))")
# where the coord bus lives:
export OMNI_COORD=~/.hermes/omni/coord
```

Run locally first to confirm it boots:

```bash
python app.py                      # http://localhost:8080
```

## 1. Cloudflare Tunnel (free, recommended) — one liner

Install `cloudflared` (https://developers.cloudflare.com/cloudflare-one/
connections/connect-networks/downloads/), then expose the dashboard:

```bash
cloudflared tunnel --url http://localhost:8080
```

It prints a `https://<random>.trycloudflare.com` URL. Open it in any browser,
anywhere — no firewall/port changes needed. For a **stable** URL (free), create
a named tunnel once:

```bash
cloudflared tunnel login                       # browser auth (one time)
cloudflared tunnel create omni-dash           # one time
cloudflared tunnel route dns omni-dash dash.<your-domain>   # optional, needs a domain
cloudflared tunnel run --url http://localhost:8080 omni-dash
```

## 2. SECURITY — carry the token in a HEADER, never the URL

> ⚠️ The tunnel URL is public. Anyone who reaches it can **view** the board.
> Mutating actions (dispatch tasks, approve destructive commands, pause agents)
> still require the token — but only if you keep it out of the URL.

**Do this (safe):** send the token as a header from your client / browser
extension / curl:

```bash
curl -H "X-OMNI-Token: $OMNI_DASHBOARD_TOKEN" \
     -X POST http://localhost:8080/api/task \
     -H 'Content-Type: application/json' \
     -d '{"title":"real work","priority":2}'
```

**Do NOT do this (leaks into Cloudflare + browser logs):**

```bash
curl "http://localhost:8080/api/task?token=$OMNI_DASHBOARD_TOKEN" ...   # ❌
```

Reasons:
- The `?token=` form lands in Cloudflare request logs, your shell history, and
  any proxy access logs. The `X-OMNI-Token` header does not.
- If you must let a non-technical operator click buttons in the UI, the dashboard
  JS must read the token from a safe place (a `localStorage` value the operator
  pastes once) and attach it as the header on every POST — never bake it into the
  served HTML or the tunnel URL.
- Treat `OMNI_DASHBOARD_TOKEN` like a password: store it in an env file
  (`chmod 600`) or a secrets manager, not in the repo or in chat.

### Hardening extras
- Run the dashboard behind the tunnel only; do **not** also open port 8080 to
  `0.0.0.0/0` on the host firewall. The tunnel is the single ingress.
- Use a **named tunnel + Cloudflare Access** to add a login wall (Google/GitHub
  SSO) in front of the whole dashboard, so even read access is gated.
- Rotate the token if it ever leaks; restart `app.py` with the new value.

## 3. Bare port-forward (NOT recommended)

Only if you have a static IP + can lock it down. Exposing `:8080` directly to the
internet without the tunnel is discouraged — the token gate is the only
protection and brute-force/`?token=` leakage become real risks. If you must:

```bash
# router: forward 8080 -> this host, source-restricted to your IP
python app.py
```

Prefer the tunnel. It is free, needs no open ports, and keeps the token in a
header where it belongs.
