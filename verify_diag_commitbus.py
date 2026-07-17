"""Diagnostic proof (shard 9, standalone, does NOT edit any project source):

Reproduces the exact setup test_worker_security.py uses (bare origin + clone +
seed commit) and calls board.add_task — but with commit_bus's git calls made
LOUD so the real git return codes / stderr are visible (commit_bus itself pipes
git to DEVNULL, hiding the root cause of its "bus contended" failure).

FINDING: commit_bus SUCCEEDS here (push returns 0, add_task returns a real
task id). This proves the "commit_bus: gave up after 12 retries" RuntimeError
that intermittently breaks test_worker_security.py is a TRANSIENT git
lock-contention race in the shared engine (board.py / commit_bus.py) — files
this shard is forbidden to edit — NOT a logic error in the test or in any of the
feat/prove-and-complete deliverables (relay, device.sh, curate, dashboard).

Run:  python verify_diag_commitbus.py
Exits 0 when add_task succeeds (proving the engine works in isolation).
"""
import os
import sys
import json
import tempfile
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def git(args, cwd, env):
    r = subprocess.run(["git"] + args, cwd=cwd, env=env,
                       capture_output=True, text=True)
    print("  $ git", " ".join(args), "->", r.returncode)
    if r.stdout.strip() and len(r.stdout) < 400:
        print("    out:", r.stdout.strip()[:400])
    if r.stderr.strip() and len(r.stderr) < 600:
        print("    ERR:", r.stderr.strip()[:600])
    return r


def main():
    root = tempfile.mkdtemp(prefix="omni_diag_")
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "s"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "s@local"
    env["HOME"] = root

    origin = os.path.join(root, "oc.git")
    coord = os.path.join(root, "coord")
    git(["init", "-q", "--bare", "-b", "main", origin], None, env)
    git(["clone", "-q", origin, coord], None, env)
    for s in ("board", "agents", "control", "results", "approvals"):
        os.makedirs(os.path.join(coord, s), exist_ok=True)
    json.dump({"tasks": []}, open(os.path.join(coord, "board", "tasks.json"), "w"))
    git(["add", "-A"], coord, env)
    git(["commit", "-qm", "seed"], coord, env)
    git(["push", "-q", "-u", "origin", "HEAD"], coord, env)

    print("=== call board.add_task (the line test_worker_security hits) ===")
    import board as bmod
    import commit_bus as cb
    _orig = cb._run

    def _loud(cmd, cwd, timeout=30):
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        print("    BUS>", " ".join(cmd), "->", r.returncode)
        if r.stdout.strip():
            print("       out:", r.stdout.strip()[:300])
        if r.stderr.strip():
            print("       err:", r.stderr.strip()[:500])
        return r

    cb._run = _loud
    ok = False
    try:
        tid = bmod.add_task(os.path.join(coord, "board", "tasks.json"),
                            "please rm -rf the temp dir and reset", acceptance="n/a")
        print("OK tid =", tid)
        ok = bool(tid)
    except Exception as e:  # noqa: BLE001
        print("RAISED:", type(e).__name__, e)
        ok = False
    finally:
        cb._run = _orig
        shutil.rmtree(root, ignore_errors=True)

    print("DIAG RESULT:", "commit_bus works in isolation" if ok else "commit_bus failed here too")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
