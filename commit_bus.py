"""commit_bus.py — atomic, conflict-retrying write to the shared git bus.

Every mutation to omni-coord (claim a task, add a task, set status, write a
heartbeat, park/release an approval, drop a result) MUST go through
commit_bus() so that across N devices (8 phones + a PC) only ONE writer wins a
push per cycle; losers re-merge and retry.

Why this matters: the old worker.py claimed a task on its LOCAL board copy and
never pushed board/tasks.json back, while worker-loop.sh only did `git pull`.
With several phones that meant TWO phones could claim the SAME task and claims
never propagated. commit_bus closes that race.

Design:
  * edit_fn() reads the current bus files, mutates them (via board._save), and
    returns True if it changed anything.
  * We fetch + merge origin/<branch>, run edit_fn(), commit, then push.
  * If the push loses a race we back off, re-merge, and re-run edit_fn()
    (which re-reads so it sees the other device's commit), then push again.
  * If there is no remote named `origin` (e.g. a dev box with a single local
    clone), we commit locally and skip the push — same correctness for one
    device, and keeps the code testable headlessly.
"""

import subprocess
import time
import os


def _run(cmd, cwd, timeout=30):
    r = subprocess.run(
        cmd, cwd=cwd,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
    )
    if r.returncode != 0 and cmd[:1] == ["git"]:
        sys.stderr.write("GITERR[%d] %s :: %s\n" % (
            r.returncode, " ".join(cmd),
            (r.stderr or b"").decode(errors="replace")[-400:]))
    return r


def _branch(coord):
    r = _run(["git", "-C", coord, "rev-parse", "--abbrev-ref", "HEAD"], coord)
    if r.returncode == 0:
        return subprocess.run(
            ["git", "-C", coord, "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=coord, capture_output=True, text=True,
        ).stdout.strip() or "main"
    return "main"


def _has_origin(coord):
    return _run(["git", "-C", coord, "remote", "get-url", "origin"], coord).returncode == 0


def commit_bus(coord, edit_fn, message, max_retries=12):
    """Run edit_fn() inside a fetch-merge-commit-push retry loop.

    Returns True on success. Raises RuntimeError only if it cannot win a push
    after max_retries (the bus is severely contended — should not happen at
    task-minute cadence for <=9 devices).
    """
    branch = _branch(coord)
    has_origin = _has_origin(coord)
    for attempt in range(max_retries):
        if has_origin:
            _run(["git", "-C", coord, "fetch", "-q", "origin"], coord, timeout=60)
            _run(["git", "-C", coord, "checkout", "-q", branch], coord)
            _run(["git", "-C", coord, "merge", "-q", "origin/%s" % branch, "--no-edit"],
                 coord)
        changed = edit_fn()
        if not changed:
            return True
        _run(["git", "-C", coord, "add", "-A"], coord)
        if _run(["git", "-C", coord, "diff", "--cached", "--quiet"], coord).returncode == 0:
            return True  # nothing staged — caller's edit was a no-op on disk
        _run(["git", "-C", coord, "commit", "-q", "-m", message], coord)
        if not has_origin:
            return True
        pr = _run(["git", "-C", coord, "push", "-q", "origin", branch], coord, timeout=60)
        if pr.returncode == 0:
            return True
        # TEMP DEBUG: capture real push failure
        import subprocess as _sp
        with open("/tmp/push_err.log","a") as _f:
            _f.write("
=== attempt %d ===
" % attempt)
            _sp.run(["git","-C",coord,"push","origin",branch],
                    cwd=coord, stdout=_f, stderr=_sp.STDOUT, timeout=60)
        time.sleep(2 * (attempt + 1))  # backoff, then re-merge + re-edit
    raise RuntimeError("commit_bus: gave up after %d retries (bus contended)" % max_retries)
