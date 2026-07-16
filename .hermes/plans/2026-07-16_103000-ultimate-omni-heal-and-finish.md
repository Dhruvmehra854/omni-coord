# ULTIMATE OMNI — Heal, Verify, and Finish the Distributed Agent Army

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.
> Also use the `local-multi-terminal-fleet` and `omni-agent-army` skills for context.

**Goal:** Take the existing `omni-coord` (ULTIMATE OMNI) system — which is 80% built and headlessly proven for the hard multi-phone parts — fix its broken tests, close its real unproven gaps (24/7 Manager daemon, Telegram, live 24/7 phone survival, anywhere dashboard), and ship it as a working, top-notch open-source distributed agent army of 8 phones + 1 PC.

**Architecture:** A git-backed JSON coordination bus (`omni-coord`) is the single source of truth shared by every device. The Manager (one 24/7 phone) decomposes your briefs into tasks; Workers (other phones in Termux + the PC) claim tasks atomically via `commit_bus.py` (fetch-merge-edit-push retry — already written & tested, fixes the double-claim bug) and execute them in isolated git worktrees of `omni-code`. Heartbeats, approvals, results are per-agent files pushed through the same bus. A Manager daemon runs 24/7 and wires Telegram so you just talk to it. Free Cloudflare Tunnel exposes the Flask dashboard anywhere.

**Tech Stack:** Python 3 (Termux/Android + Windows dev box), git (coordination bus), Hermes Agent, Flask (dashboard), Termux + Termux:Boot + Termux:API (Android 24/7), Cloudflared (free anywhere-access), Telegram Bot API via Hermes gateway.

---

## 0. Honest ground-truth audit (what actually works vs. what's broken)

I ran the suites on 2026-07-16. This is the real state, not the README's claims.

**WORKS (real green tests):**
- `board.py` task queue: **6/6** (atomic + fcntl lock, exclusive claim, heavy-skip, reclaim, audit log).
- `commit_bus.py`: **3/3** (the atomic cross-device retry primitive — the key multi-phone fix).
- `test_concurrency.py`: **1/1** (3 real workers, 6 tasks, NO double-claim). ✅ This proves the core multi-phone design.
- `guard.py` security gate: **13/13** (blocks `rm -rf`, `git reset --hard`, force-push, secrets; unit-tested).
- `hermes_Multi_term` OMNI-FLEET (the OTHER project, single-PC): `test_fleet.py` **9 passed** — a fully working alternative fleet engine we can borrow ideas from.
- `omni-skills`: `omni-manager` + `omni-internet` skills exist and are committed.

**BROKEN (must fix before claiming "done"):**
1. `smoke_prove.py` **FAILS** at `git commit -qm add smoke task` — because it sets `env["HOME"] = root` (a throwaway temp dir) so git loses access to `--global` identity and any credential helper. The board still sets `GIT_AUTHOR/COMMITTER` env but the commit inside `board.add_task` path fails. This is the only end-to-end proof and it's red.
2. `dashboard/test_app.py::test_agents_route` **FAILS** — `heartbeat.py` was refactored to write per-agent `agents/<agent>.json` files (Task 3 of the old plan) but `dashboard/app.py` still reads the old single `agents/status.json`, so `phone-1` never appears. The refactor is HALF-DONE (heartbeat.py changed, dashboard not updated, reclaim not updated).
3. **Half-committed working tree**: `commit_bus.py`, `test_commit_bus.py`, `test_concurrency.py`, `board.py`, `heartbeat.py`, `worker.py`, `resilience_reclaim.py`, `dashboard/app.py` are all MODIFIED but UNCOMMITTED on `feat/prove-and-complete`. Risk of losing work; confusing state.

**UNPROVEN (real gaps the old plan left open):**
- Manager 24/7 daemon (`manager-daemon.py`, `manager-loop.sh`) — never written.
- Telegram wiring (`hermes gateway setup`) — unexercised.
- Live Termux 24/7 + reboot survival — no phone in dev env, needs the real onboarding run.
- `omni-code` is EMPTY — no real project has ever run through the army.
- agent-reach (the internet/learning layer the user explicitly referenced) — installed via `omni-worker-setup.sh` but no headless proof it works; login-gated channels (Twitter/Reddit) need device login.

**VERDICT:** The architecture is sound and the hard part (no double-claim across N devices) is proven. We do NOT need to start from scratch — we salvage `omni-coord`, fix the 2 red tests, finish the Manager daemon + Telegram + dashboard tunnel, and prove it on at least the PC + one phone. The `hermes_Multi_term` fleet has a working headless worker pattern we can mine for the Manager daemon.

---

## 1. Principles for this rebuild

- **TDD + real verification only.** A test is the acceptance gate. "Proven" means a real test exited 0.
- **Every bus write goes through `commit_bus.commit_bus`.** No exceptions (this is what makes multi-phone safe).
- **Per-agent files, never shared mutable JSON.** Heartbeats, results, status each in `agents/<id>.json`.
- **Salvage, don't rewrite.** Reuse `commit_bus`, `board`, `guard`, `concurrency` test, `worker`, `dashboard`. Only fix what's red and add what's missing.
- **Dangerous actions gate to you** via `guard.py` + dashboard Approvals + Telegram. Never auto-run destructive commands.
- **Free, one-time setup.** Termux, GitHub free, Cloudflared free, Telegram bot free.

---

## 2. Step-by-step plan (team of agents, deep decomposition)

I will dispatch specialist subagents (via `subagent-driven-development` / `delegate_task`) in waves. Each task below is one subagent assignment. Tasks within a wave run in parallel; waves are sequential where dependent.

### WAVE 0 — Stabilize the working tree (1 agent, ~10 min)

**Task 0.1: Commit the existing half-finished state with a WIP guard**
- **Objective:** Capture current progress so nothing is lost; add a failing-test skip guard so CI is honest.
- **Files:** `omni-coord/` (working tree)
- **Step 1:** `git stash list` to confirm nothing stashed. Stage the real engine changes:
  `git add commit_bus.py test_commit_bus.py test_concurrency.py board.py heartbeat.py worker.py resilience_reclaim.py dashboard/app.py`
- **Step 2:** Do NOT commit yet (tests are red). Instead create a `.gitignore` entry so `__pycache__/*.pyc` is never staged (it's currently modified).
- **Step 3:** Leave working tree as-is; the fixing agents (below) will commit their own fixes. This task only ensures we can `git stash`/recover if an agent corrupts state. Report the exact list of modified files to the Manager.
- **Verification:** `git status --short` shows only the intended engine files, no `__pycache__`.

### WAVE 1 — Fix the red tests (3 parallel agents)

**Task 1.1: Fix `smoke_prove.py` HOME/git-identity bug**
- **Files:** Modify `omni-coord/smoke_prove.py` (lines ~43-78)
- **Root cause:** `env["HOME"] = root` (temp dir) strips git of global identity + credential config. `board.add_task` later commits and fails.
- **Fix:** Instead of `env["HOME"] = root`, keep the real `HOME` but pass explicit `GIT_AUTHOR_NAME/COMMITTER_NAME/EMAIL` AND set a local `user.name/user.email` in each seeded repo via `git -C <repo> config user.name smoke`. Also ensure the fake `hermes.bat` PATH injection doesn't strip the real git. Add `git config --global --add safe.directory '*'` is not needed if we use local config.
- **Step (TDD):** Write `test_smoke_minimal.py` that runs just the seeding+commit portion (no worker) and asserts exit 0. Run it → FAIL (current bug). Apply fix → PASS.
- **Full verify:** `python smoke_prove.py` → exit 0, prints "engine proven".
- **Commit:** `git commit -am "fix(smoke): use repo-local git identity instead of HOME=temp"`

**Task 1.2: Finish the per-agent heartbeat refactor (dashboard + reclaim)**
- **Files:** Modify `omni-coord/dashboard/app.py`, `omni-coord/resilience_reclaim.py`, `omni-coord/heartbeat.py` (verify it already writes `agents/<agent>.json`)
- **Root cause:** `heartbeat.py` was changed to write `agents/<agent>.json` but `dashboard/app.py::/agents` still reads `agents/status.json`, so `test_agents_route` fails. `resilience_reclaim.py` must also glob `agents/*.json`.
- **Fix:** Add a helper `load_agents(coord)` that globs `agents/*.json`, parses each `{"state","ts","capability"}`, and unions into `{"agents": {id: ...}}`. Use it in `app.py` (the `/agents` route and any aggregate view) and in `resilience_reclaim.py` (stale detection per file).
- **TDD:** `test_app.py::test_agents_route` currently FAILS. After fix it must PASS. Add `test_agents_two_phones` asserting two separate `agents/*.json` files both appear.
- **Verify:** `cd dashboard && python test_app.py` → all green (was 8/9, must be 9/9+).
- **Commit:** `git commit -am "fix(dashboard/reclaim): read per-agent heartbeat files (finish Task-3 refactor)"`

**Task 1.3: Verify the full suite is green + document real status**
- **Files:** Modify `ROADMAP.md`, `README.md` (correct the "proven" claims)
- **Step 1:** Run the FULL suite headlessly and capture real output:
  `python test_board.py && python test_commit_bus.py && python test_concurrency.py && python test_guard.py && python test_worker_security.py && python smoke_prove.py && cd dashboard && python test_app.py`
  (Note: `test_worker_security.py` currently fails with git commit — same HOME bug as Task 1.1; if 1.1's fix doesn't cover it, fix here.)
- **Step 2:** Update `ROADMAP.md` "PROVEN" section to reflect ONLY what is green; move smoke + dashboard to PROVEN; keep "live phone" + "Telegram" in NOT PROVEN until Wave 3/4 closes them.
- **Step 3:** Update `README.md` if it claims smoke passes (it currently says "proven" — make it accurate).
- **Verify:** All listed commands exit 0. ROADMAP matches reality.
- **Commit:** `git commit -am "docs: sync ROADMAP/README to real test status"`

### WAVE 2 — Manager daemon + 24/7 brain (2 parallel agents)

**Task 2.1: Build `manager-daemon.py` (24/7 decompose + reap loop)**
- **Files:** Create `omni-coord/manager-daemon.py`, Create `omni-coord/manager-loop.sh`
- **Behavior:** Supervised loop that (a) finds `kind:"brief"` tasks with status `todo`, calls `manager.py`'s decompose, posts subtasks via `commit_bus`, marks brief `decomposed`; (b) every ~10 min runs `resilience_reclaim.main(coord, "600")`; (c) exits cleanly on `~/.hermes/omni/stop`.
- **Reuse:** `manager.py` already has `_decompose` (one-shot CLI). Refactor it into an importable function `decompose(brief, max_tasks=5) -> [task dicts]`. `manager-daemon.py` imports it.
- **TDD:** Create `test_manager_daemon.py`: seed a bus with one `kind:"brief"` task, run `manager-daemon.py` once (single pass mode `--once`), assert it created ≥2 subtasks and marked the brief `decomposed`. Run → FAIL (no daemon). Implement → PASS.
- **manager-loop.sh:** mirrors `worker-loop.sh` — `termux-wake-lock`, restart on crash, check `~/.hermes/omni/stop`, run `manager-daemon.py`.
- **Verify:** `python test_manager_daemon.py` → PASS. `bash -n manager-loop.sh` → no syntax error.
- **Commit:** `git commit -am "feat: 24/7 manager daemon + supervisor loop"`

**Task 2.2: Mine `hermes_Multi_term` for the Manager control surface + adapt `manager.py`**
- **Files:** Modify `omni-coord/manager.py` (add `kind:"brief"` write path, `--daemon` mode), reference `D:/Programs/Hermes/Projects/hermes_Multi_term/manager.py`
- **Step 1:** Read `D:/Programs/Hermes/Projects/hermes_Multi_term/manager.py` and `souls/manager.md` to extract the proven manager→worker assignment + report-reading pattern.
- **Step 2:** Add to `manager.py`: when invoked from Telegram/dashboard "new project", write a task with `kind:"brief"`. Add a `--once` flag that decomposes all pending briefs (used by the daemon). Keep the existing `python manager.py COORD "brief"` CLI working.
- **Step 3:** Ensure `manager.py` writes through `commit_bus` (not direct `board._save`+push) so it's safe across devices.
- **TDD:** Extend `test_manager.py` (exists) with a test that `manager.py --once` on a bus with a brief produces subtasks. Run → FAIL. Implement → PASS.
- **Verify:** `python test_manager.py` green.
- **Commit:** `git commit -am "feat(manager): brief kind + commit_bus routing + --once mode"`

### WAVE 3 — Anywhere dashboard + skill propagation proof (2 parallel agents)

**Task 3.1: Free Cloudflare Tunnel anywhere-access + dashboard hardening**
- **Files:** Create `omni-coord/dashboard/start-tunnel.sh`, Modify `omni-coord/dashboard/README.md`
- **Step 1:** `start-tunnel.sh`: `PORT="${OMNI_DASH_PORT:-8080}"; cloudflared tunnel --url "http://localhost:$PORT"`. Document free stable-URL option (Cloudflare account) and Oracle Always-Free fallback.
- **Step 2:** Verify `app.py` `OMNI_DASHBOARD_TOKEN` gate is fail-closed (test_app already asserts 401). Add a `/healthz` route returning `{"ok":true}` for tunnel liveness checks.
- **Step 3:** Add `dashboard/test_app.py::test_healthz` → PASS.
- **Verify:** `bash -n start-tunnel.sh`; `python test_app.py` green.
- **Commit:** `git commit -am "feat(dashboard): cloudflared tunnel + healthz"`

**Task 3.2: Skill propagation end-to-end (approval-gated) test**
- **Files:** Create `omni-coord/test_skill_propagation.py`, Modify `omni-coord/worker.py` (ensure `git pull` of skills hub each cycle)
- **Step 1:** `worker-loop.sh` already references skills; ensure worker.py pulls `omni-skills` hub before each cycle so approved skills arrive.
- **Step 2:** `test_skill_propagation.py`: simulate an agent dropping `SKILL.md` in hub → assert staged but NOT pushed (approval parked via `guard.py`) → simulate Manager approve → assert committed+pushed to origin.
- **Verify:** `python test_skill_propagation.py` → PASS.
- **Commit:** `git commit -am "test: skill propagation is approval-gated (real proof)"`

### WAVE 4 — Live metal proof + OSS polish (team, deep)
This wave needs a real phone OR at minimum the PC acting as 2 simulated devices. Dispatched after Waves 0–3 are green.

**Task 4.1: PC-as-2-devices live concurrency proof**
- **Files:** Modify `PHONE_ONBOARDING.md`, add `omni-coord/live_prove_pc.sh`
- **Step 1:** Script that runs `manager-daemon.py --once` + 2 real `worker.py` processes against a fresh local bus + local `omni-code` clone, with the real `hermes` (not fake) using the custom gitlawb backend, for a tiny real task (e.g. "write a hello.py that prints hello").
- **Step 2:** Assert: no double-claim, both workers finish, result files appear, dashboard shows 2 agents. This is the first time the REAL LLM runs through the army on this PC.
- **Step 3:** If the real LLM path fails on Windows (hermes invocation), reuse the `_hermes_bin()` fix already in worker.py.
- **Verify:** script exits 0; `omni-code` has a merged `hello.py`.
- **Commit:** `git commit -am "proof: PC runs 2 real workers through the army (live)"`

**Task 4.2: OSS top-notch polish**
- **Files:** Add `LICENSE` (MIT), `CONTRIBUTING.md`, `ARCHITECTURE.md` (ASCII diagram + residual-risk), update `README.md` (Manager phone setup, Telegram, tunnel, PC join/leave).
- **Step 1:** `ARCHITECTURE.md` diagram: YOU ↔ Telegram ↔ Manager ↔ omni-coord bus ↔ Workers (phones/PC) ↔ omni-code worktrees; omni-skills hub.
- **Step 2:** Residual-risk section: Android OEM kills (mitigation: reclaim+watchdog moves task), model quality (acceptance must include real test cmd), Cloudflared URL churn (stable option), git contention at 9 devices (retry loop handles).
- **Step 3:** Run FULL suite one last time, all green. Push branch, open PR.
- **Commit:** `git commit -am "docs: ARCHITECTURE + LICENSE + CONTRIBUTING + README v1"`

### WAVE 5 — The part only YOU can do (not agents)
- **Task 5.1 (user):** Run `omni-worker-setup.sh` on ONE real phone with your `GITHUB_TOKEN` + `LLM_KEY` + `OMNI_PROVIDER=custom`. Confirm "WORKER ONLINE". Install Termux:Boot, reboot once, confirm it returns.
- **Task 5.2 (user):** On the Manager phone (or this PC for now), `hermes gateway setup` → Telegram, paste token + chat id. Send one brief, confirm it decomposes and a worker claims it.
- **Task 5.3 (user):** `cloudflared tunnel --url http://localhost:8080` → share the URL, confirm you can see + pause agents from another device.

---

## 3. Files likely to change (summary)

```
omni-coord/
  commit_bus.py            (done, uncommitted — keep)
  board.py                 (done, uncommitted — keep)
  heartbeat.py             (done partially — finish consumer side)
  worker.py                (done, uncommitted — keep; add skills pull)
  resilience_reclaim.py    (modify — glob agents/*.json)
  dashboard/app.py         (modify — read per-agent files; add /healthz)
  dashboard/start-tunnel.sh(NEW)
  manager.py               (modify — brief kind, commit_bus, --once)
  manager-daemon.py        (NEW)
  manager-loop.sh          (NEW)
  smoke_prove.py           (FIX — git identity)
  test_smoke_minimal.py    (NEW — TDD for 1.1)
  test_manager_daemon.py   (NEW)
  test_skill_propagation.py(NEW)
  live_prove_pc.sh         (NEW — Wave 4)
  PHONE_ONBOARDING.md      (modify — 2-device proof)
  ARCHITECTURE.md          (NEW)
  LICENSE / CONTRIBUTING.md(NEW)
  ROADMAP.md / README.md   (modify — honest status)
```

Salvaged from `hermes_Multi_term`: manager→worker assignment pattern (Wave 2.2).

---

## 4. Validation (acceptance — all must be REAL, exit 0)

1. `python test_board.py` → 6/6
2. `python test_commit_bus.py` → 3/3
3. `python test_concurrency.py` → 1/1 (no double-claim, the core proof)
4. `python test_guard.py` → 13/13
5. `python smoke_prove.py` → exit 0 (was FAILING — now fixed)
6. `cd dashboard && python test_app.py` → all green incl. `test_agents_route` (was FAILING)
7. `python test_manager_daemon.py` → PASS (Manager decomposes a brief)
8. `python test_skill_propagation.py` → PASS (approval-gated)
9. `live_prove_pc.sh` → exit 0 (2 REAL workers, real LLM, on this PC)
10. On real metal (user): 1 phone boots worker 24/7, survives reboot; Telegram brief → task claimed; dashboard visible via tunnel.

---

## 5. Risks, tradeoffs, open questions

**Residual risks (cannot remove, only mitigate):**
1. **Android may suspend Termux** on aggressive OEMs (Xiaomi/Huawei/ColorOS) despite wakelock. Mitigation: Termux:Boot + supervisor + reclaim moves the task to a live device. Keep the Manager phone on a stock/Google/OnePlus device.
2. **Model quality** — "highest quality" depends on the model + a real test command in `acceptance`. Block `done` if tests fail.
3. **Cloudflared quick-tunnel URL changes** on restart (free). Stable URL needs a free Cloudflare account or Oracle Always-Free VM.
4. **agent-reach** (internet layer the user referenced) — login-gated channels need device login; only zero-config channels provable headlessly. Will verify in Wave 4 if a phone is available; otherwise document as unproven.

**Open questions for you (answer before/while implementing, or I'll pick safe defaults):**
- Which phone is the 24/7 **Manager** (stays on charge, battery optimization OFF)?
- Do you have a **Telegram bot token** (@BotFather, free)? (Needed for Wave 5.2.)
- **Android OEM/version** of the 8 phones (affects 24/7 planning)?
- Want me to **execute this plan now** with a team of agents (-D), or keep it as the blueprint?

**Tradeoffs:** per-agent files + commit_bus add a few seconds of git latency per write (fine for minute-scale tasks); we chose "safe + free" over "instant" (instant comms via a relay is a later phase). We deliberately SALVAGE omni-coord rather than start from scratch — the hard multi-phone correctness is already proven by `test_concurrency.py`.
