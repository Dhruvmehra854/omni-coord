# SHARD 1 (omni_build__shard_1) — SLICE OWNERSHIP + INTERFACE

Shard 1 owns **deliverable (2): `scripts/device.sh`** — the Manager-side device
registration helper. This is a NEW file group, disjoint from every other shard's
slice. It does NOT touch any forbidden/owned file (manager.py, board.py,
worker-loop.sh, worker.py, relay/*, dashboard/app.py, curate.py, README.md).

## Files I created / own (verified)
- `scripts/device.sh`            — bash helper: `add <name> <light|heavy>`,
                                   `remove <name>`, `list`.
- `scripts/test_device.sh`       — standalone verification gate (7/7 green).
- `scripts/INTERFACE_device_shard1.md` — this contract doc.

## Interface contract (stable — other shards can rely on this)

### `device.sh add <name> <light|heavy>`
- Prints the exact one-line installer the device must run (token-clone form
  from README, with `OMNI_AGENT_NAME=<name>` pinned and `OMNI_HEAVY=1` added
  for heavy).
- Writes `agents/<name>.json` (the coord bus agent registry) as:
  ```json
  {"state": "provisioning", "ts": <epoch>, "capability": "light"|"heavy"}
  ```
  This schema is byte-compatible with `heartbeat.py`'s writer, so
  `board.aggregate_heartbeats()` picks the agent up immediately (it keys on the
  `"state"` field). The device flips `provisioning` -> `idle` on first boot.

### `device.sh remove <name>`
- Marks the device paused by appending `<name>` to `control/paused.json`:
  ```json
  {"paused": ["name1", "name2", ...]}   # sorted, de-duplicated
  ```
  This is EXACTLY the schema `dashboard/app.py`'s pause/resume route reads and
  writes (`_ensure_control()` defaults to `{"paused": []}`; pause does
  `paused.add(aid)` then `ctrl["paused"] = sorted(paused)`). So a `remove`
  here is equivalent to pausing from the dashboard — no schema drift.

### Env
- `OMNI_COORD` — repo root (default: parent of scripts/).
- `OMNI_REPO` (default `Dhruvmehra854/omni-coord`), `OMNI_BRANCH` (default `main`).

### Validation gate
```
bash scripts/test_device.sh     # 7/7 — real temp-coord harness, no network
```

## Do NOT touch (owned by other shards / forbidden)
relay/* (shard 5), curate.py, dashboard/app.py + dashboard/DEPLOY.md (deliverable 5
shard), README.md skill section, manager.py, board.py, worker-loop.sh, worker.py.

## Test-suite status on this branch (evidence, not my files)
- test_board.py ............. 6/6 PASS
- test_resilience.py ........ 6/6 PASS
- test_guard.py ............. ALL_PASS
- test_worker_security.py ... FAIL (line 39 real `git commit` in temp dir —
                                 pre-existing/environmental, NOT my file)
- dashboard/test_app.py ..... 8 PASS + 1 FAIL (`test_agent_log_route` — the
                                 deliverable-5 shard's `/api/agents/<aid>/log`
                                 route returns None; in-flight, NOT my file.
                                 I did not edit dashboard/app.py.)
- scripts/test_device.sh .... 7/7 PASS  (my slice)
