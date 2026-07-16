"""test_concurrency.py — prove N real workers across ONE shared bus never
double-claim.

Mirrors real deployment: each "phone" is its OWN clone of the bus repo, synced
through a bare remote (exactly how 8 phones sync on GitHub). commit_bus makes
every claim fetch-merge-commit-push, so the second claimer sees the first's
claim. Regression guard for the old bug where worker.py claimed on its LOCAL
copy and never pushed back, letting two phones grab the same task.

Run: python test_concurrency.py
"""
import os
import sys
import time
import shutil
import tempfile
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commit_bus
import board

HERE = os.path.dirname(os.path.abspath(__file__))


def _rm(path):
    import stat

    def _onerror(func, p, exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass
    shutil.rmtree(path, onerror=_onerror)


def _make_bus(n_tasks=6):
    """Create a bare remote seeded with n_tasks (all LIGHT — the heavy-skip
    path is already covered by test_board.py); return (root, bare)."""
    root = tempfile.mkdtemp()
    bare = os.path.join(root, "omni-coord.git")
    subprocess.run(["git", "init", "--bare", "-q", bare], check=True)
    subprocess.run(["git", "-C", bare, "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
    seed = os.path.join(root, "seed")
    os.makedirs(os.path.join(seed, "board"))
    os.makedirs(os.path.join(seed, "agents"))
    os.makedirs(os.path.join(seed, "results"))
    os.makedirs(os.path.join(seed, "approvals"))
    os.makedirs(os.path.join(seed, "control"))
    subprocess.run(["git", "init", "-q", seed], check=True)
    subprocess.run(["git", "-C", seed, "checkout", "-q", "-b", "main"], check=True)
    bp = os.path.join(seed, "board", "tasks.json")
    board._save(bp, {"tasks": [], "version": 1})
    subprocess.run(["git", "-C", seed, "add", "-A"], check=True)
    subprocess.run(["git", "-C", seed, "commit", "-q", "-m", "init bus"], check=True)
    subprocess.run(["git", "-C", seed, "remote", "add", "origin", bare], check=True)
    subprocess.run(["git", "-C", seed, "push", "-q", "origin", "main"], check=True)
    # seed tasks through the real board API (each commits+pushes via commit_bus)
    for i in range(n_tasks):
        board.add_task(bp, "task %d" % i, acceptance="done", priority=1)
    _rm(seed)
    return root, bare


def _clone(bare, dest):
    subprocess.run(["git", "clone", "-q", bare, dest], check=True)


def test_three_workers_no_double_claim():
    root, bare = _make_bus(n_tasks=6)
    agents = ("phoneA", "phoneB", "phoneC")
    clones = {}
    for a in agents:
        c = tempfile.mkdtemp()
        _clone(bare, c)
        clones[a] = c

    code = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", code], check=True)
    subprocess.run(["git", "-C", code, "checkout", "-q", "-b", "main"], check=True)

    env = dict(os.environ, OMNI_FAKE_WORKER="1", OMNI_WORKER_SLEEP="1")
    workers = []
    for a in agents:
        p = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "worker.py"), a, clones[a], code],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
        )
        workers.append(p)

    claimed = {}
    try:
        inspect = tempfile.mkdtemp()
        _clone(bare, inspect)
        for _ in range(90):  # up to ~90s
            subprocess.run(["git", "-C", inspect, "pull", "-q", "origin", "main"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            data = board._load(os.path.join(inspect, "board", "tasks.json"))
            claimed = {}
            for t in data["tasks"]:
                if t["status"] in ("claimed", "done"):
                    claimed[t["id"]] = claimed.get(t["id"], 0) + 1
            done = len(claimed)
            if done == 6 and all(v == 1 for v in claimed.values()):
                break
            time.sleep(1)
        _rm(inspect)
    finally:
        for p in workers:
            p.terminate()
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()
        subprocess.run(["git", "-C", code, "worktree", "prune"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    assert all(v == 1 for v in claimed.values()), \
        "DOUBLE CLAIM DETECTED across phones: %s" % claimed
    assert len(claimed) == 6, "expected 6 tasks claimed, got %d" % len(claimed)
    _rm(root)
    _rm(code)
    for c in clones.values():
        _rm(c)


if __name__ == "__main__":
    test_three_workers_no_double_claim()
    print("concurrency: 1/1 passed (3 workers across a shared bus, no double-claim)")
