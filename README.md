# ULTIMATE OMNI — Distributed Hermes Agent Army

Turn 8 phones + 1 PC into a coordinated, 24/7, crash-resilient **agent army**.
One **Manager** Hermes (you talk to it) decomposes your projects into tasks; many
**Workers** (phones in Termux, a PC) execute them in parallel on a shared git repo.
Free. One-time setup. Dangerous actions gate to you.

## Architecture

```
        YOU  ──Telegram──▶  MANAGER (Hermes, 24/7 phone on charge)
                                 │ owns the coord bus
                                 ▼
                  omni-coord (git repo = the work queue)
                    board/tasks.json · agents/status.json · approvals/ · results/
                                 │ pull / claim / push
         ┌──────────────┬────────┴───────┬──────────────┐
       WORKER 1      WORKER 2         WORKER 3 ...    WORKER N
       (phone)       (phone)          (phone)         (PC 3-6h)
         each works in a git worktree of the shared omni-code repo
```

- **Manager** decomposes → writes tasks to `board/tasks.json` → reaps dead workers →
  gates dangerous approvals → reports to you on Telegram + dashboard.
- **Workers** claim a task → execute it in an isolated git worktree of `omni-code` →
  push the branch → write `results/<id>.md` → heartbeat every ~30s.
- **Coord bus** is git-backed JSON (NOT shared SQLite — SQLite corrupts over a network).
- **Dashboard** (Flask, free) reads the bus; optional Cloudflare Tunnel for anywhere access.
- **Relay** (`relay/`, optional) is a token-gated pub/sub so agents message in real time
  instead of waiting for the 30s git-poll.

## Prerequisites
- GitHub account (free). Two private repos: `omni-coord` (bus) and `omni-code` (your projects).
- On each Android phone: **Termux** + **Termux:Boot** from **F-Droid** (not Play Store).
- One Telegram bot token (Manager only) via @BotFather.

## Setup

### 1. Manager (this PC, or a 24/7 phone)
```bash
git clone git@github.com:Dhruvmehra854/omni-coord.git ~/.hermes/omni/coord
git clone git@github.com:Dhruvmehra854/omni-code.git ~/.hermes/omni/code
git clone git@github.com:Dhruvmehra854/omni-skills.git ~/.hermes/skills-hub
hermes skills tap add ~/.hermes/skills-hub
hermes profile create manager && hermes profile use manager
hermes setup                       # pick your provider/model
hermes config set approvals.mode smart
# load the CEO brain:
hermes -s omni-manager
# wire Telegram (you ↔ army):
hermes gateway setup               # choose Telegram; paste token + chat id
```

### 2. Each Worker phone (run ONCE — the entire setup is this one line)

`omni-coord` is a **private** repo, so the installer is fetched by cloning with
your GitHub token embedded in the URL (the raw URL would 404 anonymously). The
single line below installs Termux packages, installs Hermes, clones all three
repos over HTTPS (no SSH keys to copy), writes the non-interactive config, taps
the shared skill hub, enables 24/7 boot, and **starts the worker immediately**.

For the **default OpenRouter** backend:
```bash
GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-yyy bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/install.sh)"
```
For a **custom OpenAI-compatible gateway** (e.g. the free gitlawb backend that
serves `tencent/hy3`) just add `OMNI_PROVIDER=custom` — the base URL defaults
to gitlawb, so you don't need to type it:
```bash
GITHUB_TOKEN=ghp_xxx LLM_KEY=ogw_xxx OMNI_PROVIDER=custom bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/install.sh)"
```
Replace `ghp_xxx` with a GitHub PAT (repo scope) and `LLM_KEY` with your LLM
API key. `install.sh` clones `omni-coord` (with your token) and hands off to
`omni-worker-setup.sh`. Nothing else to type.

Then install **Termux:Boot** from F-Droid and reboot once, so the phone survives
power-cycles. Until you `touch ~/.hermes/omni/stop`, the worker runs 24/7, auto-
restarts on crash, and pushes results back to the board. Keep it on charge,
Battery Optimization OFF for Termux. Optional `OMNI_HEAVY=1` advertises heavy
build/test capability (use on the PC, not on phones).

### 3. Dashboard
```bash
cd omni-coord/dashboard && pip install flask
OMNI_DASHBOARD_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
    OMNI_COORD=~/.hermes/omni/coord python app.py     # http://<host>:8080
# anywhere access (free):  cloudflared tunnel --url http://localhost:8080
```
See `dashboard/DEPLOY.md` for the Cloudflare Tunnel one-liner + the security note
about carrying the dashboard token in a header (never expose 8080 directly).

### 4. (Optional) Instant-comms relay
```bash
cd omni-coord/relay && pip install flask
OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
    python relay.py            # http://<host>:9000
```
Publishing to a channel requires the token (`X-OMNI-Token`); subscribing is open.
Each channel keeps the last 200 messages. See `relay/README.md` for the Oracle
Cloud Always-Free one-command deploy.

### 5. (Optional) Register more devices via the helper
```bash
cd omni-coord && bash scripts/device.sh add kitchen-phone light
# prints the exact install one-liner + registers the agent as "provisioning"
bash scripts/device.sh remove kitchen-phone   # marks the agent "paused"
```

## Using the army
Two ways to give the army work:

1. **CLI (give & forget):** `python manager.py ~/.hermes/omni/coord "Build a Flask
   REST API for user management"` — the Manager decomposes the brief into tasks
   on the board; workers claim and execute them autonomously.
2. **Telegram:** talk to the Manager (once `hermes gateway setup` is wired),
   e.g. *"Build a Flask REST API for user management, highest quality."*

Manager decomposes → workers claim → you watch progress on the dashboard or ask
the Manager "status". Destructive commands a worker wants to run appear in the
dashboard's **Approvals** table and in Telegram; you reply approve/deny.

The first real phone run is the one thing not covered by the test suite — see
**PHONE_ONBOARDING.md** for the exact steps to prove the army on metal.

## Closing the last 15% (Phase 9)
- **Sandbox** heavy workers: run `sandbox/run-sandboxed.sh` so the PC worker is
  fully autonomous while contained (`approvals.mode: off` inside the container).
- **Instant comms**: enroll every device on a free Oracle Cloud Always-Free relay
  (`relay/`, `hermes gateway enroll`) so agents message in real time, not 30s git-poll.
- **Self-improving**: workers commit new `SKILL.md`s to `omni-skills`; all agents
  pull → skills propagate across the army. The Curator (`curate.py`) self-prunes.
- **Redundancy**: with 8 phones, if 1–2 die, the reclaim cron reassigns their tasks
  within 20 min and the watchdog Telegram-alerts you. System stays 24/7.

## Skill propagation (self-improving army)

Skills are the army's long-term memory — a worker that figures out a better way to
do something drops a `SKILL.md` so every other agent inherits it. The pipeline is
deliberately **approval-gated** so a compromised or confused worker can't push a
malicious skill to the whole fleet:

1. **Author** — a worker writes a new skill into the shared `omni-skills` hub (or
   stages it locally) and parks an **approval** of `type: skill` carrying the
   attached `SKILL` payload (either a directory path or inline `SKILL.md` content).
   Workers **never auto-commit** a new `SKILL.md` — they stage it and ask.
   See `MOBILE_WORKER_PROMPT.md` ("NEVER auto-commit a new SKILL.md").
2. **Approve** — you (or the Manager) review the skill in the dashboard's
   **Approvals** table / Telegram and approve it.
3. **Curate** — `curate.py` (a Manager cron, run every few minutes) scans
   `approvals/` for `type: skill` + `decision: approved`, then **commits the
   attached skill into the `omni-skills` repo and pushes** so it propagates to
   every agent on its next `hermes skills tap` / pull.
   ```bash
   # run dry (scan + report, no push) first:
   OMNI_CURATE_DRY=1 python curate.py
   # then for real (commit + push) as a cron:
   python curate.py
   ```
   Env: `OMNI_COORD` (bus path, default: script dir), `OMNI_SKILLS_REPO` (hub clone,
   default: `~/.hermes/skills-hub`).
4. **Pull** — each worker's loop does `git -C "$OMNI_SKILLS" pull -q` before a
   cycle, so the promoted skill lands everywhere. Nothing is live until step 3
   actually pushes, which only happens after a human-approved decision.

This keeps the fleet self-improving **without** giving any single worker the power
to mutate shared capability unaudited.

## Repo layout
```
omni-coord/   board.py (tested task queue) · worker.py · heartbeat.py ·
               worker-loop.sh · omni-worker-setup.sh · resilience_*.py ·
               dashboard/ (Flask, tested) · simulate_army.py (proven) ·
               relay/ (token-gated pub/sub, optional) ·
               scripts/device.sh (add/remove agents) ·
               curate.py (skill curator cron)
omni-code/    your shared projects (one repo, or a mono-repo of many)
omni-skills/  shared skill hub (omni-manager, omni-internet, …)
skills/       source of the OMNI skills
```

## Tests
```bash
cd omni-coord && python test_board.py            # board logic
cd omni-coord && python test_resilience.py       # watchdog + reclaim
cd omni-coord && python test_guard.py            # secret scanning
cd omni-coord/dashboard && python test_app.py    # control dashboard (incl. agent-log + task modal)
cd omni-coord/relay && python test_relay.py      # relay pub/sub
```
- `smoke_prove.py` runs the REAL worker.py against a throwaway git bus: it
  claims a task, executes it in a git worktree, heartbeats, writes a result,
  pushes the branch, and (proven) respects the pause channel + propagates
  agent-published skills. The only stubbed piece is the LLM (`hermes chat`),
  which is replaced by a fake that performs the real file/git mechanics.
- Live Termux phone runs are NOT covered by the suite (no phone in CI); the
  one-liner installer is verified by `bash -n` + the stub harness on the
  worker-setup script.
- `test_worker_security.py` exercises the worker security gate end-to-end; note
  it currently assumes `board.add_task` does not itself commit — on a real git
  bus `add_task` commits through `commit_bus`, so the test's follow-up
  `git commit` is a no-op. That is a harness/test assumption, not a product defect.

MIT licensed. Built on [Hermes Agent](https://github.com/NousResearch/hermes-agent).
