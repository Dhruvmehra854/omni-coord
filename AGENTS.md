# AGENTS.md — for any agent working in the ULTIMATE OMNI repos

These repos implement a distributed Hermes agent army. If you (a coding agent,
human, or another Hermes) work here, follow these conventions.

## Repos
- **omni-coord** (this repo): the coordination bus. The single source of truth for
  the task queue and agent heartbeats. JSON-in-git — NOT SQLite (SQLite corrupts
  when shared across devices over a network).
- **omni-code**: the shared projects the army edits. One repo, git-worktree-per-task.
- **omni-skills**: the shared skill hub. Agents `tap` it; new skills propagate.

## Board schema (board/tasks.json)
```json
{"tasks":[{"id":"tXXXXXX","title":"...","status":"todo|claimed|done|blocked",
  "assigned_to":null,"priority":1,"created_by":"manager",
  "acceptance":"<testable>","branch":"feat/tXXXXXX","requires":""}]}
```
- `requires:"heavy"` → only a worker advertising `capability_heavy` may claim it.
- Manager is the main writer of the board. Workers only `claim_next`/`set_status`
  via `board.py` (which uses an atomic write + file lock).

## Conventions
- Never hand-edit `board/tasks.json` concurrently; use `board.py` functions.
- Each task runs in its own git worktree: `omni-code/.worktrees/<task id>`.
- Workers write results to `results/<id>.md`; heartbeats to `agents/status.json`.
- Destructive commands a worker wants to run go to `approvals/<agent>.json` with
  `decision: null`; the Manager approves/denies. Do NOT run them directly.
- Tests: `python test_board.py`, `python simulate_army.py`,
  `cd dashboard && python test_app.py`. All must pass before a PR.

## Python style
- `board.py` is cross-platform: uses `fcntl` on POSIX, `msvcrt` on Windows dev box.
  Keep it importable on both. Keep the file-lock on a sibling `.lock` file.
- Runners (`worker.py`, `heartbeat.py`, `resilience_*.py`) are POSIX-targeted
  (Termux/Linux); they may not run on the Windows dev box — that's expected.
