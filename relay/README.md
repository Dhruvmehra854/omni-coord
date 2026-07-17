# ULTIMATE OMNI · relay

A tiny, token-gated **pub/sub event bus** for the OMNI agent army. It lets the
Manager, the dashboard, and the phone workers exchange low-latency events
(heartbeat pings, "new task available" nudges, log lines) without hammering the
git-backed coord board. The board stays the source of truth for *durable* state;
`relay` is the *transient* nervous system.

* **Port:** `9000` (override with `OMNI_RELAY_PORT`)
* **Publish:** `POST /pub/<chan>` — requires the relay token (`X-OMNI-Token` header or `?token=`)
* **Subscribe:** `GET /sub/<chan>` — open; optional `?after=<seq>` to resume
* **Channel cap:** each channel keeps the newest **200** messages (ring buffer)
* **Zero deps beyond Flask** — no DB, no redis, no external state.

## Routes

| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET | `/health` | none | `{"ok": true, "channels": N}` |
| GET | `/channels` | token | map of channel -> message count |
| POST | `/pub/<chan>` | token | body `{"msg": <any JSON>}`; returns `{"ok", "seq", "len"}` |
| GET | `/sub/<chan>` | none | optional `?after=<seq>`; returns `{"msgs": [...]}` |

Channel names must match `^[A-Za-z0-9._-]{1,64}$` — anything else is `400`,
so a crafted name can never escape the channel namespace. `seq` is **global**
monotonic across all channels (use `?after=<seq>` per-channel to resume).

## Run it locally

```bash
pip install flask
OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(16))") \
OMNI_RELAY_PORT=9000 \
python relay.py
```

## Example

```bash
# publisher (Manager / worker) — needs the token
curl -X POST http://HOST:9000/pub/alerts \
  -H "X-OMNI-Token: $OMNI_RELAY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"msg":{"level":"warn","text":"phone-3 heartbeat lagging"}}'

# subscriber (dashboard drawer, or any device) — no token needed
curl http://HOST:9000/sub/alerts
```

## Deploy on Oracle Cloud Always-Free (1 command)

The Always-Free tier gives you an `Ampere A1` VM (up to 4 OCPUs / 24 GB RAM) or
the `VM.Standard.E2.1.Micro` (1 OCPU / 1 GB) at **$0 forever**. Either works for
this relay. The single command below:

1. launches the free micro instance,
2. installs Flask + Python,
3. drops `relay.py` into `/opt/omni-relay`,
4. generates a random token,
5. runs it on `0.0.0.0:9000` under `nohup` so it survives the SSH session.

> Prereq: the Oracle CLI `oci` configured with a profile that can provision in
> your Always-Free tenancy (`oci setup config`). Replace `<<COMPARTMENT_OCID>>`
> with your compartment OCID and `<<SSH_PUBKEY>>` with your public key.

```bash
oci compute instance launch \
  --availability-domain "$(oci iam availability-domain list --query 'data[0].name' --raw-output)" \
  --shape VM.Standard.E2.1.Micro --shape-config '{"memoryInGBs":1,"ocpus":1}' \
  --compartment-id <<COMPARTMENT_OCID>> --image-id $(oci compute image list \
  --compartment-id <<COMPARTMENT_OCID>> --operating-system Oracle-Linux \
  --query 'data[?contains("display-name","2024.05")].id | [0]' --raw-output) \
  --subnet-id $(oci network subnet list --compartment-id <<COMPARTMENT_OCID>> \
  --query 'data[0].id' --raw-output) --assign-public-ip true \
  --ssh-authorized-keys-file <(echo "<<SSH_PUBKEY>>") \
  --user-data-file <(cat <<'CLOUDINIT'
#cloud-config
packages: [python3, python3-pip]
runcmd:
  - pip3 install --user flask
  - mkdir -p /opt/omni-relay
  - curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/feat/prove-and-complete/relay/relay.py -o /opt/omni-relay/relay.py
  - TOKEN=$(python3 -c "import secrets;print(secrets.token_hex(16))") ; echo "OMNI_RELAY_TOKEN=$TOKEN" > /opt/omni-relay/env
  - cd /opt/omni-relay && (OMNI_RELAY_PORT=9000 nohup env $(cat env) python3 relay.py > /opt/omni-relay/relay.log 2>&1 &)
  - echo "OMNI relay token: $TOKEN"   # copy this; you need it to publish
CLOUDINIT
) && echo "LAUNCHED — wait ~90s then: omi instance list"
```

After launch, grab the public IP (`oci compute instance list-vnics ...`), open
TCP `9000` in the security list, and point your workers/dashboard at
`http://<PUBLIC_IP>:9000` (publish with the printed token). Done.

> **Security:** only `POST /pub` is privileged; `GET /sub` and `/health` are
> open by design (subscribe-only is safe — no state is mutated). To expose the
> relay beyond your VCN, front it with `cloudflared` or the OMNI dashboard
> tunnel and keep port `9000` closed to the public internet — publish calls
> must come from trusted hosts only.

## Tests

```bash
python test_relay.py     # 7/7: token-gating, round-trip, cap eviction, etc.
```

Verified against live HTTP on `127.0.0.1:9000` (health 200, unauthorized pub
401, authorized pub 200, sub round-trip 200).
