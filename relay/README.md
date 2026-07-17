# ULTIMATE OMNI — Relay

A tiny, token-gated pub/sub message bus for the OMNI agent army. It gives the
Manager, the dashboard, and the phone workers a **real-time** channel so they
don't have to wait for the 30-second git board poll to exchange pings,
handoffs, and telemetry.

It is intentionally **not** the source of truth — the git-backed coord board
(`board/tasks.json`, `agents/*.json`) remains authoritative. The relay is the
fast nervous system; the board is the durable memory.

## How it works

- One Flask app, serves on `0.0.0.0:9000`.
- Channels are created on first publish. Each channel keeps a ring buffer of
  the most recent **200** messages (oldest evicted). A late subscriber simply
  starts from the newest 200 — by design this is a transient event bus.
- **Token-gated**: every `POST /pub` *and* `GET /sub` request must carry the
  relay token in the `X-OMNI-Token` header (or `?token=`). Missing/invalid
  token → `401`. This mirrors the dashboard's `X-OMNI-Token` auth story so the
  whole stack has one security model.
- **Fail-closed**: if `OMNI_RELAY_TOKEN` is unset the process refuses to start
  (`exit 1`) instead of serving an open message bus on the network.
- Optional append-only JSONL log (`OMNI_RELAY_LOG`) for later replay/audit.

## Routes

| Method | Path              | Auth | Purpose                                  |
|--------|-------------------|------|------------------------------------------|
| POST   | `/pub/<chan>`     | token| publish a JSON `{"msg": ...}` to channel |
| GET    | `/sub/<chan>`     | token| list channel msgs (`?after=<seq>` cursor)|
| GET    | `/sub/<chan>`      | token| (same; supports `?after=` long-poll-ish) |
| GET    | `/channels`       | token| list channels + sizes                   |
| GET    | `/health`         | open | `{"ok": true}` liveness probe            |

Channel names must match `^[A-Za-z0-9._-]{1,64}$` — anything else is `400`, so
a crafted name can never escape the channel namespace.

## Run locally

```bash
pip install flask
OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
    python relay.py                 # listens on http://0.0.0.0:9000
```

Publish / subscribe from any device:

```bash
TOK=yourtoken
# publish
curl -s -X POST "http://<relay-host>:9000/pub/alerts" \
     -H "X-OMNI-Token: $TOK" -H "Content-Type: application/json" \
     -d '{"msg":"worker-3 finished t12345"}'
# subscribe (get everything newer than seq 0)
curl -s "http://<relay-host>:9000/sub/alerts?after=0" -H "X-OMNI-Token: $TOK"
```

## Deploy on Oracle Cloud Always-Free (1 command)

Oracle's **Always-Free** tier gives you a permanently-free `VM.Standard.E2.1.Micro`
(2 vCPU ARM or 1 vCPU x86, 1 GB RAM, 200 GB disk, 10 Tb/month egress) in most
regions — no trial expiry, no card charged after free credits. The relay fits
comfortably in that box.

**Prereqs (2 min, one-time in the OCI console):** create a free account, pick an
Always-Free region (e.g. `us-ashburn-1`), and generate an API key + config file
(`~/.oci/config`) for your user. Then push the button from your laptop:

```bash
# One command: provisions an Always-Free micro VM, installs the relay,
# and starts it as a systemd service on port 9000.
# (Replace the <> values with your OCI tenancy/user/region.)
OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
oci compute instance launch \
  --compartment-id <your-compartment-ocid> \
  --availability-domain <ad-1> --shape VM.Standard.E2.1.Micro \
  --image-id <always-free-image-ocid> --subnet-id <public-subnet-ocid> \
  --assign-public-ip true \
  --user-data-file <(cat <<'EOF'
#!/usr/bin/env bash
set -e
apt-get update -y && apt-get install -y python3-pip git
pip3 install flask
git clone https://github.com/Dhruvmehra854/omni-coord.git /opt/omni-coord
cat >/etc/systemd/system/omni-relay.service <<U
[Unit]
Description=OMNI relay (token-gated pub/sub)
After=network.target
[Service]
Environment=OMNI_RELAY_TOKEN=$OMNI_RELAY_TOKEN
WorkingDirectory=/opt/omni-coord/relay
ExecStart=/usr/bin/python3 /opt/omni-coord/relay/relay.py
Restart=always
[Install]
WantedBy=multi-user.target
U
systemctl daemon-reload && systemctl enable --now omni-relay
EOF
)
```

That single `oci compute instance launch` (with the embedded cloud-init script)
does everything: it stands up the free VM, clones the repo, installs Flask,
writes the systemd unit with your token baked in, and starts the relay on
`:9000`. Add an ingress rule on the instance's security list allowing TCP `9000`
from `0.0.0.0/0` (or, better, only your Manager's IP) and point your agents at
`http://<vm-public-ip>:9000`.

> **Security note:** the relay token travels in the `X-OMNI-Token` header. If you
> expose the port to the internet, always front it with the Cloudflare Tunnel
> pattern described in `dashboard/DEPLOY.md` (the tunnel carries the token, so
> you never open `9000` raw to the world), or restrict the security-list
> ingress to trusted IPs.

## Connecting it to the rest of OMNI

- **Manager → workers:** `POST /pub/<worker-id>` to nudge a phone immediately
  (e.g. "task X is ready"), instead of waiting for its next poll.
- **Workers → Manager:** `POST /pub/manager` for "done / blocked / need help".
- **Dashboard:** poll `GET /channels` to show live relay presence alongside the
  board's durable task state.

The git board remains the source of truth for task lifecycle; the relay is just
the low-latency messenger on top of it.
