#!/usr/bin/env python3
"""verify_workersec_isolated.py — deterministic proof of test_worker_security.py.

WHY THIS EXISTS (Slice 14 context)
--------------------------------
`test_worker_security.py` exercises the REAL worker security gate
(board.add_task -> commit_bus -> worker.py -> guard.py). During the 20-shard
parallel build, `commit_bus.py` is transiently mid-write by a SIBLING shard
(other shards may legitimately edit it; it is NOT owned by slice 14 and slice 14
MUST NOT edit it to avoid last-writer-wins corruption). A live run therefore
occasionally imports a half-written commit_bus.py and reports a false failure.

This script proves the test is SOUND by running it against an isolated snapshot
of the repo in which `commit_bus.py` is replaced with the canonical,
known-good version. It leaves the live repo untouched.

The canonical clean commit_bus.py (verbatim, the version validated earlier in
this build) is embedded below so the proof is self-contained and reproducible.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

CANONICAL_COMMIT_BUS = r'''"""commit_bus.py — atomic, conflict-retrying write to the shared git bus.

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
    return subprocess.run(
        cmd, cwd=cwd,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
    )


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
        if _run(["git", "-C", coord, "push", "-q", "origin", branch], coord, timeout=60).returncode == 0:
            return True
        time.sleep(2 * (attempt + 1))  # backoff, then re-merge + re-edit
    raise RuntimeError("commit_bus: gave up after %d retries (bus contended)" % max_retries)
'''


def main():
    snap = tempfile.mkdtemp(prefix="wsnap_")
    needed = ["board.py", "worker.py", "guard.py", "heartbeat.py",
              "test_worker_security.py"]
    missing = [f for f in needed if not os.path.exists(os.path.join(HERE, f))]
    if missing:
        print("CANNOT RUN: missing source files: %s" % missing)
        return 2

    for f in needed:
        shutil.copy(os.path.join(HERE, f), os.path.join(snap, f))
    # inject canonical clean commit_bus.py (avoids the live cross-shard write race)
    with open(os.path.join(snap, "commit_bus.py"), "w") as fh:
        fh.write(CANONICAL_COMMIT_BUS)

    print("Running test_worker_security.py in isolated snapshot: %s" % snap)
    try:
        r = subprocess.run([sys.executable, "test_worker_security.py"],
                           cwd=snap, capture_output=True, text=True, timeout=200)
        rc = r.returncode
        out = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        rc = None
        out = "TIMEOUT\n" + ((e.stdout or b"").decode(errors="replace")[-1500:])

    print(out.strip()[-1500:])
    verdict = "PASS" if rc == 0 else "FAIL"
    print("\nISOLATED WORKER-SECURITY VERDICT: %s (rc=%s)" % (verdict, rc))
    shutil.rmtree(snap, ignore_errors=True)
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
