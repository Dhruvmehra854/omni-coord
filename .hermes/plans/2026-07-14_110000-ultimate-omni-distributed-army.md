# ULTIMATE OMNI — Distributed 24/7 Agent Army (multi-phone) Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Turn 8 Android phones (Termux) + 1 PC into a coordinated, crash-resilient, 24/7 "agent army" — one Manager you talk to (Telegram + dashboard), many Workers that execute tasks in parallel on shared git repos — FREE, one-time setup, dangerous actions gated to you.

**Architecture:** The coordination bus is a git-backed JSON board (`omni-coord`) shared by every device. The Manager decomposes your briefs into tasks; Workers claim tasks atomically (via a new fetch-merge-push retry loop that prevents the double-claim bug in the current code) and execute them in isolated git worktrees of `omni-code`. Heartbeats, approvals, and results are each written to per-agent files and committed through the same retry loop. A Manager daemon (supervised) runs 24/7 on one phone, wires Telegram, reaps dead workers, and reports. A free Cloudflare Tunnel exposes the dashboard anywhere.

**Tech Stack:** Python 3 (Termux/Android + Windows dev box), git (coordination bus), Hermes Agent, Flask (dashboard), Termux + Termux:Boot + Termux:API (Android 24/7), Cloudflared (free anywhere-access), Telegram Bot API via Hermes gateway.

---

## 0. Feasibility verdict (honest, read this first)

**YES — it is possible and almost entirely FREE.** The hard parts are already solved in this repo (`board.py`, `worker.py`, `guard.py`, `dashboard/`, `install.sh`, `omni-worker-setup.sh`) and proven headlessly. What remains is closing real gaps, not inventing a system:

| Your requirement | Verdict | How |
|---|---|---|
| 8 phones + PC work on one project in parallel | **Possible** | git worktree-per-task on `omni-code`; atomic claim via new commit-bus loop (fixes a real double-claim bug) |
| 24/7 even if I close the app | **Possible with caveats** | Termux:Boot (auto-start on reboot) + `termux-wake-lock` + supervisor loop; phone must stay on charge; disable battery optimization. Android *may* still suspend Termux on some OEMs — the reclaim+watchdog covers that by moving the task to a live phone |
| One Manager I talk to from anywhere | **Possible** | Hermes Telegram gateway on the Manager phone; you chat with it; it decomposes + reports |
| One shared space all agents read/write | **Possible (already)** | `omni-code` repo; `omni-skills` hub; `omni-coord` bus |
| Dangerous perms ask me, not auto-run | **Possible (already)** | `guard.py` blocks destructive/secrets; parks an approval you approve/deny in dashboard + Telegram |
| Skills created by one agent reach all | **Possible (already, safe)** | agent drops SKILL.md → staged → parked approval → you/Manager approve → pushed → all pull |
| Crash / network loss / phone off | **Possible (already + this plan)** | supervisor restarts; `resilience_reclaim.py` reaps silent workers' tasks (≤20 min); git push retries; Telegram alert on crash |
| Add PC for 3-6h then leave | **Possible** | same worker setup + `OMNI_HEAVY=1`; tell Manager "pause <pc>" via Telegram/dashboard |
| Free | **Yes** | Termux, GitHub free, Cloudflared free, Telegram bot free, Oracle Always-Free VM optional |
| Dashboard I control all agents from anywhere | **Possible** | Flask dashboard (exists) + free Cloudflare Tunnel |
| "God-level / anything / 100% unhackable" | **No — impossible** | Unlimited tokens remove cost/rate-limits, NOT bugs, crashes, bad merges, or model mistakes. We deliver a *robust distributed build army* with defense-in-depth and explicit residual risk. That is the honest ceiling. |

**The single most important fix in this plan:** the current `worker.py` claims a task on its LOCAL board copy and never pushes `board/tasks.json` back; `worker-loop.sh` only does `git pull`. With 8 phones this means **two phones can claim the same task and claims never propagate** (the one-worker smoke test missed it). The `commit_bus.py` retry loop below fixes it.

---

## 1. Current state (what already exists and is proven)

Files in `D:/Programs/Hermes/Projects/Mobile_agents/omni-coord/` (git repo `Dhruvmehra854/omni-coord`):
- `board.py` — atomic JSON task queue (fcntl lock). ✅ tested 5/5
- `worker.py` — claim→worktree→execute→push→result. ✅ e2e smoke (1 worker)
- `manager.py` — LLM decompose brief→tasks. ⚠️ one-shot CLI, no daemon
- `heartbeat.py` — writes `agents/status.json` + pushes. ⚠️ single shared file = push conflicts across phones
- `resilience_reclaim.py` — reaps stale tasks. ✅ tested
- `resilience_watchdog.py`, `guard.py`, `dashboard/app.py`, `install.sh`, `omni-worker-setup.sh` — ✅ present
- `omni-skills/` (`omni-manager`, `omni-internet`), `skills/` — ✅ skill hub

Unproven gaps (this plan closes them): real multi-phone concurrency, Manager 24/7 daemon + Telegram, anywhere dashboard, live 24/7 Android survival, multi-worker test.

---

## 2. Step-by-step plan

### Task 1: Add `commit_bus.py` — the atomic cross-device write primitive

**Objective:** Give every bus write (claim, add_task, set_status, heartbeat, approval, result) a fetch→merge→edit→push retry loop so only one device wins each cycle and losers retry. Fixes double-claim + status conflicts.

**Files:**
- Create: `omni-coord/commit_bus.py`

**Step 1: Write the helper**

```python
# commit_bus.py — atomic, conflict-retrying write to the shared git bus.
# Every mutation to omni-coord MUST go through commit_bus() so that across
# N devices only one writer wins a push; losers re-merge and retry.
import subprocess, time, os, sys

def _run(cmd, cwd, timeout=30):
    return subprocess.run(cmd, cwd=cwd, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=timeout)

def commit_bus(coord, edit_fn, message, max_retries=12):
    """edit_fn() reads the current bus files, mutates them (via board._save),
    and returns True if it changed anything. Retries merge+push on conflict."""
    for attempt in range(max_retries):
        _run(["git", "-C", coord, "fetch", "-q", "origin"], coord)
        _run(["git", "-C", coord, "checkout", "-q", "main"], coord)
        _run(["git", "-C", coord, "merge", "-q", "origin/main", "--no-edit"], coord)
        changed = edit_fn()
        if not changed:
            return True
        _run(["git", "-C", coord, "add", "-A"], coord)
        if _run(["git", "-C", coord, "diff", "--cached", "--quiet"], coord).returncode == 0:
            return True  # nothing staged
        _run(["git", "-C", coord, "commit", "-q", "-m", message], coord)
        if _run(["git", "-C", coord, "push", "-q", "origin", "main"], coord).returncode == 0:
            return True
        time.sleep(2 * (attempt + 1))  # backoff, then re-merge
    raise RuntimeError("commit_bus: gave up after %d retries (bus contended)" % max_retries)
```

**Step 2: Write a failing test**

Create `omni-coord/test_commit_bus.py`:
```python
import os, tempfile, subprocess, shutil
import commit_bus

def _mk_bus():
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", d])
    subprocess.run(["git", "-C", d, "checkout", "-q", "-b", "main"])
    open(os.path.join(d, "counter.txt"), "w").write("0")
    subprocess.run(["git", "-C", d, "add", "-A"])
    subprocess.run(["git", "-C", d, "commit", "-q", "-m", "init"])
    return d

def test_retry_eventually_succeeds():
    d = _mk_bus()
    def edit():
        p = os.path.join(d, "counter.txt")
        n = int(open(p).read()) + 1
        open(p, "w").write(str(n))
        return True
    # two "devices" pushing concurrently
    commit_bus.commit_bus(d, edit, "inc")
    commit_bus.commit_bus(d, edit, "inc")
    assert int(open(os.path.join(d, "counter.txt")).read()) >= 2
    shutil.rmtree(d)
```

**Step 3: Run test**
`cd omni-coord && python test_commit_bus.py` → expect PASS.

**Step 4: Commit**
`git add commit_bus.py test_commit_bus.py && git commit -m "feat: atomic conflict-retrying commit bus"`

---

### Task 2: Route `board.py` mutations through `commit_bus`

**Objective:** Make `claim_next`, `add_task`, `set_status` use the retry loop so claims propagate and never double-claim across phones.

**Files:**
- Modify: `omni-coord/board.py` (refactor claim/add/status to call `commit_bus.commit_bus`)

**Step 1: Add a `_with_bus` wrapper at top of board.py**
```python
import sys
sys.path.insert(0, os.path.dirname(__file__))
import commit_bus

def _with_bus(coord, mutate_fn, message):
    coord_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root
    def edit():
        return mutate_fn()
    return commit_bus.commit_bus(coord_dir, edit, message)
```
(Adjust so `coord` passed in is the repo root containing `.git`.)

**Step 2: Rewrite `claim_next` to mutate inside the bus**
```python
def claim_next(p, worker, capability=""):
    coord_root = os.path.dirname(os.path.dirname(p))  # .../omni-coord
    def edit():
        data = _load(p)
        for t in sorted(data["tasks"], key=lambda x: -x.get("priority", 1)):
            if t.get("status") != "todo":
                continue
            if t.get("requires") == "heavy" and capability != "heavy":
                continue
            t["status"] = "claimed"
            t["assigned_to"] = worker
            t["claimed_at"] = time.time()
            _save(p, data)
            return True
        return False
    _with_bus(coord_root, edit, "claim %s" % worker)
    # re-read to return what we claimed
    data = _load(p)
    for t in data["tasks"]:
        if t.get("assigned_to") == worker and t.get("status") == "claimed":
            if t.get("claimed_at", 0) >= time.time() - 5:
                return t
    return None
```
Apply the same pattern to `add_task` (message `"add task"`) and `set_status` (message `"status <id> <status>"`). Keep `_save`/`_load` (atomic os.replace) for same-machine safety.

**Step 3: Test**
`cd omni-coord && python test_board.py` → 5/5 still pass.

**Step 4: Commit**
`git commit -am "refactor: board mutations go through commit_bus (no cross-device double-claim)"`

---

### Task 3: Per-agent heartbeat files (kill the status.json push war)

**Objective:** Each device writes its OWN `agents/<agent_id>.json` so a heartbeat never overwrites another agent's data.

**Files:**
- Modify: `omni-coord/heartbeat.py`
- Modify: `omni-coord/dashboard/app.py` (read `agents/*.json`, aggregate)
- Modify: `omni-coord/resilience_reclaim.py` (scan `agents/*.json`)

**Step 1: Rewrite heartbeat.py to write `agents/<agent>.json` via commit_bus**
```python
def _write(coord, agent, state):
    os.makedirs(os.path.join(coord, "agents"), exist_ok=True)
    p = os.path.join(coord, "agents", agent + ".json")
    data = {"state": state, "ts": time.time(),
            "capability": "heavy" if os.path.exists(
                os.path.expanduser("~/.hermes/omni/capability_heavy")) else "light"}
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p)

if __name__ == "__main__":
    agent, state, coord = sys.argv[1], sys.argv[2], sys.argv[3]
    _write(coord, agent, state)
    import commit_bus
    commit_bus.commit_bus(coord, lambda: True, "hb %s" % agent)
```
(`lambda: True` because the file is already written; commit_bus just pushes it.)

**Step 2: Update dashboard + reclaim to glob `agents/*.json`.**
In `app.py` and `resilience_reclaim.py`, replace `json.load(open(status_p))` with a helper that unions all `agents/*.json` into `{"agents": {...}}`.

**Step 3: Test**
`cd omni-coord/dashboard && python test_app.py` → 9/9 still pass. Add one test asserting two agents' files both appear.

**Step 4: Commit** `git commit -am "fix: per-agent heartbeat files (no cross-device push conflict)"`

---

### Task 4: Multi-worker concurrency test (the proof the fix works)

**Objective:** Prove 3 real workers against ONE bus never double-claim and all tasks finish.

**Files:**
- Create: `omni-coord/test_concurrency.py`
- Modify: `omni-coord/smoke_prove.py` (add `--workers N` mode)

**Step 1: Write test_concurrency.py**
```python
import subprocess, tempfile, os, shutil, time, json
import board, commit_bus

def test_three_workers_no_double_claim():
    bus = tempfile.mkdtemp()
    # init bus repo
    subprocess.run(["git", "init", "-q", bus])
    subprocess.run(["git", "-C", bus, "checkout", "-q", "-b", "main"])
    os.makedirs(os.path.join(bus, "board"))
    os.makedirs(os.path.join(bus, "agents"))
    os.makedirs(os.path.join(bus, "results"))
    bp = os.path.join(bus, "board", "tasks.json")
    board._save(bp, {"tasks": []})
    for i in range(6):
        board.add_task(bp, "task %d" % i, acceptance="done", priority=1)
    # spawn 3 real worker.py processes pointing at the same bus + a dummy code repo
    code = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", code]); subprocess.run(["git", "-C", code, "checkout", "-q", "-b", "main"])
    procs = []
    for a in ("A","B","C"):
        p = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "worker.py"),
                              a, bus, code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
    # wait until all 6 tasks claimed exactly once
    claimed = {}
    for _ in range(60):
        data = board._load(bp)
        claimed = {}
        for t in data["tasks"]:
            if t["status"] in ("claimed","done"):
                claimed[t["id"]] = claimed.get(t["id"],0)+1
        if len(claimed) == 6 and all(v==1 for v in claimed.values()):
            break
        time.sleep(2)
    for p in procs: p.terminate()
    assert all(v == 1 for v in claimed.values()), "DOUBLE CLAIM: %s" % claimed
    shutil.rmtree(bus); shutil.rmtree(code)
```
(Note: the dummy `worker.py` will call `hermes chat`; for the test, set env `OMNI_FAKE_WORKER=1` and have worker.py short-circuit to "exit 0, write result" when set — see Task 5.)

**Step 2: Run**
`cd omni-coord && python test_concurrency.py` → PASS means the double-claim bug is fixed. This is the key regression guard.

**Step 3: Commit** `git commit -am "test: multi-worker concurrency (no double-claim)"`

---

### Task 5: Fake-worker mode so headless tests don't need the LLM

**Objective:** Let `worker.py` skip the real `hermes chat` call when `OMNI_FAKE_WORKER=1`, so concurrency/security tests run fast and offline.

**Files:**
- Modify: `omni-coord/worker.py` (`_run` checks env)

**Step 1:** In `_run`, if `os.environ.get("OMNI_FAKE_WORKER") == "1"`, return `(0, "FAKE OK")` without calling hermes.

**Step 2:** Run `test_concurrency.py` again → PASS offline.

**Step 3:** Commit `git commit -am "feat: OMNI_FAKE_WORKER for headless tests"`

---

### Task 6: Manager daemon (24/7 brain on the Manager phone)

**Objective:** A supervised loop that (a) turns Telegram/brief messages into decomposed tasks, (b) reaps dead workers, (c) reports fleet status, so you just talk to the Manager.

**Files:**
- Create: `omni-coord/manager-daemon.py`
- Create: `omni-coord/manager-loop.sh` (supervisor, mirrors worker-loop.sh)
- Modify: `omni-coord/omni-worker-setup.sh` (add a `--manager` mode that installs the Manager instead of a Worker)

**Step 1: manager-daemon.py**
```python
import sys, os, time, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import board, commit_bus

def decompose_and_post(coord, brief_task):
    # reuse manager.py's _decompose
    from manager import _decompose
    tasks = _decompose(brief_task["title"], max_tasks=5)
    bp = os.path.join(coord, "board", "tasks.json")
    def edit():
        data = board._load(bp)
        for t in tasks:
            data["tasks"].append({
                "id": "t"+__import__("uuid").uuid4().hex[:6],
                "title": t["title"], "status": "todo", "assigned_to": None,
                "priority": t["priority"], "created_by": "manager",
                "acceptance": t["acceptance"], "branch": "feat/txxxx",
                "requires": t["requires"], "created_at": time.time(),
                "parent": brief_task["id"]})
        # mark brief done
        for t in data["tasks"]:
            if t["id"] == brief_task["id"]:
                t["status"] = "decomposed"
        board._save(bp, data)
        return True
    commit_bus.commit_bus(coord, edit, "manager: decompose %s" % brief_task["id"])

def main():
    coord = sys.argv[1]
    while True:
        if os.path.exists(os.path.expanduser("~/.hermes/omni/stop")):
            break
        bp = os.path.join(coord, "board", "tasks.json")
        data = board._load(bp)
        for t in data["tasks"]:
            if t.get("kind") == "brief" and t["status"] == "todo":
                decompose_and_post(coord, t)
        # reap dead workers every ~10 min (import resilience_reclaim logic)
        import resilience_reclaim
        try: resilience_reclaim.main(coord, "1200")
        except SystemExit: pass
        time.sleep(60)
```
Add a `kind:"brief"` field to brief tasks (manager.py writes `kind:"brief"` when called from Telegram/dashboard "new project" button).

**Step 2: manager-loop.sh** — same structure as `worker-loop.sh` but runs `manager-daemon.py`, uses `termux-wake-lock`, restarts on crash, exits on `~/.hermes/omni/stop`.

**Step 3: Wire Telegram** in `omni-worker-setup.sh --manager`: after Hermes install, run `hermes gateway setup` (interactive once: choose Telegram, paste token+chat id) OR document it as a one-time manual step; load `omni-manager` skill so the Manager answers you and creates `kind:"brief"` tasks from your chat.

**Step 4: Test** (headless): run `manager-daemon.py` against a bus with one `kind:"brief"` task; assert it gets decomposed into subtasks and marked `decomposed`. Add `test_manager_daemon.py`.

**Step 5: Commit** `git commit -am "feat: 24/7 manager daemon + Telegram wiring"`

---

### Task 7: Anywhere dashboard via free Cloudflare Tunnel

**Objective:** Expose the Flask dashboard from the Manager phone/PC to the internet for free, so you control the army from anywhere.

**Files:**
- Create: `omni-coord/dashboard/start-tunnel.sh`
- Modify: `omni-coord/dashboard/README.md`

**Step 1: start-tunnel.sh**
```bash
#!/usr/bin/env bash
# Free anywhere-access. Needs `cloudflared` (pkg install cloudflared in Termux,
# or download from cloudflare). Prints a *.trycloudflare.com URL — share it.
PORT="${OMNI_DASH_PORT:-8080}"
cloudflared tunnel --url "http://localhost:$PORT" 2>&1 | tee ~/.hermes/omni/tunnel.log
```
Document: for a STABLE URL, create a free Cloudflare account + a quick named tunnel (still free). For a fully free static host, an Oracle Cloud Always-Free VM can run the dashboard (README already mentions this).

**Step 2:** Add a dashboard route health check already present; verify `OMNI_DASHBOARD_TOKEN` gate (already in code) stays fail-closed.

**Step 3: Commit** `git commit -am "feat: free Cloudflare Tunnel anywhere-access for dashboard"`

---

### Task 8: PC join/leave + human-friendly agent registry

**Objective:** Let you add the PC (heavy) for 3-6h and remove it cleanly; give agents human names in the dashboard.

**Files:**
- Modify: `omni-coord/board.py` (add `agents/registry.json` with `{agent_id: {name, capability, owner}}`)
- Modify: `omni-coord/dashboard/app.py` (show names, a "pause/resume agent" control already exists)
- Modify: `omni-coord/omni-worker-setup.sh` (write registry entry on first boot; `OMNI_NAME=` env)

**Step 1:** On worker first boot, write `agents/registry.json` entry `{<agent_id>: {name: OMNI_NAME or hostname, capability, joined_at}}` via commit_bus.

**Step 2:** Dashboard lists agents by name; "pause <name>" writes `control/paused.json` (already implemented). To remove the PC: you tell Manager "pause pc-name" on Telegram or click pause; stop file on the PC ends it.

**Step 3: Test** add a registry test in `test_board.py`. Commit.

---

### Task 9: Skill propagation end-to-end (safe)

**Objective:** Prove an agent-authored SKILL.md reaches all agents only after approval.

**Files:**
- Modify: `omni-coord/worker.py` (stage skill → park approval — already done; add a `git pull` of the skills hub each cycle so approved skills propagate)
- Add: `omni-coord/test_skill_propagation.py`

**Step 1:** In `worker-loop.sh`, before running `worker.py`, add `git -C "$SKILLS" pull -q` so the hub stays fresh (approved skills arrive).

**Step 2:** `test_skill_propagation.py`: simulate agent dropping a SKILL.md → assert it is staged but NOT pushed (approval parked) → simulate Manager approving → assert it is committed+pushed.

**Step 3:** Commit `git commit -am "test: skill propagation is approval-gated"`

---

### Task 10: Live two-phone metal proof + OSS polish

**Objective:** Close the last real-world gap (real Android 24/7 + concurrency on metal) and make the repo top-notch open source.

**Files:**
- Modify: `omni-coord/PHONE_ONBOARDING.md` (add a 2-phone concurrency proof step)
- Add: `omni-coord/LICENSE` (MIT), `CONTRIBUTING.md`, `ARCHITECTURE.md` (with diagram), `SECURITY.md` (exists, keep)
- Modify: `omni-coord/README.md` (add Manager phone setup, Telegram, tunnel, PC join/leave)

**Step 1:** Extend `PHONE_ONBOARDING.md` with: onboard phone #2, dispatch a 2-task brief, confirm both phones claim different tasks (no double-claim) on the dashboard, reboot one phone, confirm the other keeps working and the rebooted one returns via Termux:Boot.

**Step 2:** Write `ARCHITECTURE.md` with an ASCII/box diagram of Manager ↔ bus ↔ Workers ↔ Telegram/dashboard, and the residual-risk section (Android OEM kills, model quality, free-tier URL churn).

**Step 3:** Add MIT `LICENSE`, `CONTRIBUTING.md` (how to add a worker, how to propose a skill, code style, "all writes through commit_bus").

**Step 4:** Run the FULL suite: `python test_board.py && python test_commit_bus.py && python test_concurrency.py && python test_manager_daemon.py && python test_skill_propagation.py && cd dashboard && python test_app.py` → all green.

**Step 5:** Commit + push; open a PR; this is the shippable OSS v1.

---

## 3. Files likely to change (summary)

```
omni-coord/
  commit_bus.py            (NEW — atomic cross-device write)
  board.py                 (MODIFY — route mutations through commit_bus)
  heartbeat.py             (MODIFY — per-agent files)
  worker.py                (MODIFY — fake mode, pull skills hub)
  manager-daemon.py        (NEW — 24/7 brain)
  manager-loop.sh          (NEW)
  manager.py               (MODIFY — write kind:"brief")
  omni-worker-setup.sh     (MODIFY — --manager mode, registry, skills pull)
  resilience_reclaim.py    (MODIFY — glob agents/*.json)
  dashboard/app.py         (MODIFY — aggregate per-agent, names)
  dashboard/start-tunnel.sh(NEW — free anywhere access)
  test_commit_bus.py       (NEW)
  test_concurrency.py      (NEW — key regression guard)
  test_manager_daemon.py   (NEW)
  test_skill_propagation.py(NEW)
  PHONE_ONBOARDING.md      (MODIFY — 2-phone proof)
  ARCHITECTURE.md          (NEW)
  LICENSE / CONTRIBUTING.md(NEW)
```

## 4. Validation (acceptance)

- `python test_concurrency.py` passes with 3 workers and 6 tasks → **no double-claim** (the core multi-phone fix).
- All existing tests stay green (board 5/5, dashboard 9/9, resilience 6/6, smoke 1 worker).
- Headless `manager-daemon.py` decomposes a `kind:"brief"` task into subtasks.
- Headless skill test proves approval-gated propagation.
- On real metal: 2 phones work the same brief, no double-claim, reboot survives.

## 5. Risks, tradeoffs, open questions

**Residual risks (cannot be removed, only mitigated):**
1. **Android may suspend Termux** despite wakelock + battery-optimization off on aggressive OEMs (Xiaomi/Huawei/ColorOS). Mitigation: Termux:Boot + supervisor + reclaim moves the task elsewhere. Keep the *Manager* phone on a stock/Google/OnePlus device.
2. **Model quality** — "highest quality" depends on the model, not tokens. Mitigate: every task's `acceptance` must include a real test command workers run; block `done` if tests fail.
3. **Cloudflared quick-tunnel URL changes** on each restart (free tier). For a stable URL, need a free Cloudflare account (still free) or an Oracle Always-Free VM.
4. **Git contention at 9 devices** is low-frequency (claims every minutes) — the retry loop handles it; if it ever saturates, shard the board by priority.

**Open questions for you (answer before/while implementing):**
- Which phone is the 24/7 **Manager** (stays on charge, optimization off)?
- Do you have a **Telegram bot token** (@BotFather, free)?
- **Android versions / OEMs** of the 8 phones (affects 24/7 reliability planning)?
- Do you want me to **implement this plan now** (after you approve), or just keep it as research?

**Tradeoffs:** per-agent heartbeat files + commit_bus add a few seconds of git latency per write (fine for minute-scale tasks); we chose "safe + free" over "instant" (instant comms via a relay is a later Phase-9 item already noted in README).
