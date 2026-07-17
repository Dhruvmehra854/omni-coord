# SHARD OWNERSHIP INTERFACE MANIFEST

This file records which shard owns which NEW file group so 20 parallel workers
don't clobber each other (last-writer-wins corruption is the enemy).

## Shard 5 (omni_build__shard_5) — CLAIMED SLICE
OWNER: relay/ module (NEW directory, fully disjoint)

- `relay/relay.py`            — Flask token-gated pub/sub server, port 9000.
- `relay/README.md`           — Oracle Cloud Always-Free 1-command deploy doc.
- `relay/test_relay.py`       — standalone verification gate (self-contained).
- `relay/requirements.txt`    — flask pin for the relay service.

### Interface contract other shards can rely on (stable)
- POST /pub/<chan>  body: raw bytes or JSON; header `X-OMNI-TOKEN: <token>`
  (or `?token=`). Publishes a message to channel `<chan>`.
- GET  /sub/<chan>  header `X-OMNI-TOKEN` (or `?token=`). Returns JSON
  `{"channel":..., "messages":[...]}` — up to last 200 messages (cap).
- GET  /health      no auth — returns `{"ok":true}`.
- Channel names: `[A-Za-z0-9._-]+`, max 64 chars.
- Token: env `OMNI_RELAY_TOKEN` (server) / same on client. If server token empty,
  ALL requests 401 (fail-closed) except /health.
- Each stored message: {"ts": iso, "chan": ..., "data": <json or raw string>}.

### DO NOT TOUCH (owned by other shards / forbidden by task)
manager.py, board.py, worker-loop.sh, worker.py, dashboard/app.py,
dashboard/DEPLOY.md, scripts/device.sh, curate.py, README.md skill section.
