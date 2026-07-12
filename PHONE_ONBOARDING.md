# PHONE ONBOARDING — close the last gap (live Termux)

Everything below the engine is PROVEN headlessly (see ROADMAP.md). The one
thing no test can do is boot the worker on a real Android phone. This is the
exact first-phone procedure to close that gap.

## What you need
- An Android phone with Termux + Termux:Boot from F-Droid (NOT Play Store).
- A GitHub PAT (repo scope) in `GITHUB_TOKEN`.
- Your LLM key in `LLM_KEY` (OpenRouter sk-... or gitlawb ogw_...).
- Battery Optimization OFF for Termux; phone on charge.

## Step 1 — one command boots a worker
```bash
GITHUB_TOKEN=ghp_xxx LLM_KEY=ogw_xxx OMNI_PROVIDER=custom \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/install.sh)"
```
For the default OpenRouter backend, drop `OMNI_PROVIDER=custom`.
The installer installs Termux packages, Hermes, clones the 3 repos, configures
the model, taps the skill hub (incl. agent-reach internet), and starts the
worker. It prints "WORKER ONLINE" when live.

## Step 2 — verify the worker is really alive (don't trust the log alone)
On your PC (or any clone of omni-coord):
```bash
python resilience_watchdog.py ~/.hermes/omni/coord
# expect: "all 1 agent(s) alive" within ~30s of the worker starting
python -c "import json;print(json.load(open('agents/status.json')))"
# expect the phone's agent id with a recent 'ts'
```

## Step 3 — dispatch a real task (give & forget)
```bash
python manager.py ~/.hermes/omni/coord "Build a Flask REST API for user management"
# tasks appear on the board; the phone claims + executes them
```
Or use the dashboard (DASHBOARD section) to add a task from your phone.

## Step 4 — watch + control
- Dashboard: `cd omni-coord/dashboard && OMNI_COORD=~/.hermes/omni/coord python app.py`
  → http://<host>:8080. From anywhere: `cloudflared tunnel --url http://localhost:8080`.
  Add tasks, approve/deny destructive commands, pause/resume agents.
- Approvals: if a worker wants a risky command, it parks in `approvals/<agent>.json`
  and waits. Approve/deny via dashboard or by editing the file.

## Step 5 — 24/7 + reboot survival
- Install Termux:Boot from F-Droid, reboot the phone once. The worker restarts
  automatically (worker-loop.sh supervisor + Termux:Boot).
- Stop anytime: `touch ~/.hermes/omni/stop`.

## Step 6 — scale to 8 phones
Repeat Step 1 on each phone. Each gets a unique agent id. The Manager reclaims
stale tasks if one dies (resilience_reclaim.py, run on a cron). The dashboard
shows all of them.

## Proof checklist (tick as you go)
- [ ] Worker prints "WORKER ONLINE" and `resilience_watchdog.py` shows it alive
- [ ] `manager.py` brief → tasks appear on the board
- [ ] Phone claims a task (board status → claimed, agent heartbeat updates)
- [ ] Task reaches `done`, result in `results/<id>.md`, branch pushed to omni-code
- [ ] Reboot phone → worker returns within a minute (Termux:Boot)
- [ ] Dashboard add/approve/pause works from your phone

When all six are ticked, ULTIMATE OMNI is proven on metal, not just in sim.
