# ULTIMATE OMNI — Roadmap & Proven Status (honest)

Last updated: 2026-07-12. Branch: feat/prove-and-complete.

## The one truth
Unlimited tokens remove COST and RATE-LIMITS. They do NOT remove bugs, crashes,
stuck agents, git conflicts, dead phones, or model garbage. "Smooth / god-level"
comes from hardening + a proven smoke run, not from tokens.

## PROVEN (real verification, this branch)
- board.py task queue: 5/5 unit tests (atomic + fcntl lock)
- dashboard control: 9/9 tests (4 read + 5 control routes: add task, approve/deny,
  pause/resume) — verified the control routes mutate the real bus
- resilience: 6/6 tests (watchdog alive/silent/crashed, reclaim stale/keep-alive,
  CLI entrypoint) — README "both tested" claim is now TRUE
- worker security gate (test_worker_security.py): a task whose title/result
  matches a destructive pattern is BLOCKED from auto-commit, parks an approval,
  and is NOT pushed — proven. guard.py also refuses to commit leaked secrets.
- dashboard: mutating routes now REQUIRE OMNI_DASHBOARD_TOKEN (fail-closed if
  unset); read-only GET routes stay open. 10/10 tests incl. 401 gate.
- audit trail: board.audit_log appends every approval/pause/security-block to
  coord/audit.log (append-only, unit-tested in test_board.py).
- END-TO-END SMOKE (smoke_prove.py): runs the REAL worker.py against a throwaway
  git bus. One task proven through the full loop:
    claimed -> executed in a git worktree -> heartbeat recorded ->
    result written -> branch pushed -> status done
  ALSO proven in the same run:
    - PAUSE channel: a paused agent did NOT claim the task (dashboard pause works)
    - SKILL-GEN: an agent-published SKILL.md was committed to the shared hub
  Only the LLM (`hermes chat`) is stubbed (a fake that does the real file/git
  mechanics); every other piece is the production code.

## FIXED THIS BRANCH (real bugs, not cosmetic)
1. worker.py: `hermes` was invoked by bare name — fails silently on Windows
   (CreateProcess won't append extensions). Added `_hermes_bin()` to resolve the
   executable cross-platform (shebang on Termux/Linux, .bat/.cmd on Windows).
2. worker.py: pause was a NO-OP — dashboard's pause button did nothing. Worker
   now reads `control/paused.json` and idles until resumed.
3. worker.py: skill-gen is now automatic — a SKILL.md an agent drops in the hub
   is committed + pushed so all agents inherit it.
4. omni-worker-setup.sh: installs agent-reach (internet layer) and taps the
   omni-internet skill so every worker has real web/YouTube/Reddit/X learning.
5. Dashboard: was READ-ONLY; now a real control surface (add task, approve/deny,
   pause/resume) wired through board.py + git push.

## STILL NOT PROVEN (honest gaps)
- Live Termux phone run: no phone in this environment. The installer + worker
  are proven by `bash -n` + unit/smoke tests, but a real Android device booting
  the worker 24/7 + surviving a reboot is unexercised here.
- Telegram gateway (`hermes gateway setup`) wiring: unexercised.
- omni-code (your projects): still empty — drop real work in.
- agent-reach login-gated channels (Twitter/Reddit/etc.) need device login;
  only zero-config channels are provable headlessly.
- Manager auto-decompose loop (omni-manager skill) exercised by design, not by
  a live run against a real project.

## Verdict
The engine is PROVEN end-to-end on a real git bus. The remaining risk is
device/onboarding (Termux, reboot persistence, Telegram), which needs a phone
to close. You can now trust the architecture with real projects; the first
phone onboarding is the final real-world proof.
