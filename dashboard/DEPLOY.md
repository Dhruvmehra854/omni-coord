# ULTIMATE OMNI — Dashboard Deployment

The control dashboard (`dashboard/app.py`, Flask) is a **privileged control surface**:
it can add tasks, approve/deny destructive commands a worker raised, and
pause/resume agents. Treat its deployment like you would an SSH port — never
expose it to the open internet without the protections below.

## 1. Local / LAN (simplest, fine for a trusted network)

```bash
cd omni-coord/dashboard
pip install flask
OMNI_COORD=~/.hermes/omni/coord \
OMNI_DASHBOARD_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
  python app.py          # serves http://0.0.0.0:8080
```

Open `http://<this-host>:8080` from any device on the same network.

> The token is **required**. If `OMNI_DASHBOARD_TOKEN` is unset the dashboard
> refuses to start (fail-closed) instead of serving an open control panel.

## 2. Anywhere access — Cloudflare Tunnel (free, ~1 command)

Do **NOT** forward port 8080 through your router. Use a Cloudflare Tunnel so
the dashboard is reachable from anywhere without punching a hole in your firewall
and without the raw port ever being public:

```bash
# on the machine running the dashboard:
cloudflared tunnel --url http://localhost:8080
# -> prints a https://<random>.trycloudflare.com URL you can open from any phone
```

For a **stable** URL (not the rotating `trycloudflare.com` one), authenticate
once and create a named tunnel:

```bash
cloudflared tunnel login
cloudflared tunnel create omni-dash
cloudflared tunnel route dns omni-dash dash.example.com
cloudflared tunnel run --url http://localhost:8080 omni-dash
```

## 3. SECURITY — the token rides in the header, never the URL

The dashboard's token is a **shared secret, not a per-user credential**. The
important rule: **carry it in the `X-OMNI-Token` request header (or `?token=`
query param), and keep it OUT of the tunnel URL / logs.**

Why this matters:
- A Cloudflare Tunnel URL (`https://dash.example.com`) is just a network
  path. It does **NOT** authenticate anyone. The dashboard still demands the
  token on every mutating (POST) request.
- If you ever bake the token into a bookmarkable URL
  (`https://dash.example.com/?token=SECRET`), it can leak into:
  - Cloudflare/Tunnel access logs,
  - your shell history / browser history,
  - any proxy or uptime-monitor between you and the tunnel.

**Correct pattern (token in header):**
```
GET  /            → no token needed (read-only UI shell)
GET  /api/board  → no token needed (read-only)
POST /api/task    → MUST carry  X-OMNI-Token: <token>   (else 401)
POST /api/approval→ MUST carry  X-OMNI-Token: <token>   (else 401)
POST /api/agent/<id>/<pause|resume> → MUST carry X-OMNI-Token: <token>
```

The matching server-side gate (in `dashboard/app.py`):
```python
@app.before_request
def _require_token():
    if request.method == "GET":
        return None                      # read-only routes stay open
    tok = request.headers.get("X-OMNI-Token") or request.args.get("token") or ""
    if tok and tok == DASHBOARD_TOKEN:
        return None
    return jsonify({"ok": False, "error": "missing or invalid token"}), 401
```

### Hardening checklist
- [ ] `OMNI_DASHBOARD_TOKEN` is a long random value (≥24 bytes of entropy),
      generated per deployment, **not** committed to git.
- [ ] The token is sent via `X-OMNI-Token` header / `?token=` only — never
      embedded in the host part of a URL.
- [ ] The tunnel URL is treated as untrusted transport; the token is the only
      thing that authorizes a write.
- [ ] If you must log requests, **redact** the `X-OMNI-Token` header and the
      `?token=` query before writing to any log.
- [ ] Prefer a named tunnel + `cloudflared access` (Cloudflare Access) in front
      if multiple humans use the dashboard — that adds an identity layer on top of
      the shared token.

## 4. Reverse-proxy note (nginx / caddy)

If you terminate TLS with a proxy instead of cloudflared, forward the header
through so the dashboard can read it:

```nginx
location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header X-OMNI-Token $http_x_omni_token;  # pass header through
    proxy_set_header Host $host;
}
```

The dashboard binds `0.0.0.0:8080` by default; bind to `127.0.0.1` if the
proxy is the only entry point.
