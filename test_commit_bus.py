"""test_commit_bus.py — prove the atomic cross-device write primitive works."""
import os
import sys
import time
import stat
import shutil
import tempfile
import subprocess
import commit_bus

HERE = os.path.dirname(os.path.abspath(__file__))


def _rm(path):
    """Robust rmtree that strips git's read-only bits (Windows .git/objects)."""
    def _onerror(func, p, exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass
    shutil.rmtree(path, onerror=_onerror)


def _mk_repo(remote=None):
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", d], check=True)
    subprocess.run(["git", "-C", d, "checkout", "-q", "-b", "main"], check=True)
    open(os.path.join(d, "counter.txt"), "w").write("0")
    subprocess.run(["git", "-C", d, "add", "-A"], check=True)
    subprocess.run(["git", "-C", d, "commit", "-q", "-m", "init"], check=True)
    return d


def _edit_inc(d):
    def edit():
        p = os.path.join(d, "counter.txt")
        n = int(open(p).read()) + 1
        open(p, "w").write(str(n))
        return True
    return edit


def test_local_commit_succeeds():
    d = _mk_repo()
    try:
        commit_bus.commit_bus(d, _edit_inc(d), "inc")
        commit_bus.commit_bus(d, _edit_inc(d), "inc")
        assert int(open(os.path.join(d, "counter.txt")).read()) == 2
    finally:
        _rm(d)


def test_noop_returns_without_commit():
    d = _mk_repo()
    try:
        # edit_fn returns False -> no commit, no push, returns True
        assert commit_bus.commit_bus(d, lambda: False, "noop") is True
        # only the init commit exists
        out = subprocess.run(["git", "-C", d, "rev-list", "--count", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
        assert out == "1"
    finally:
        _rm(d)


def test_remote_push_retries_on_contention():
    # A bare repo as 'origin'; two CLONES push concurrently; both must land.
    base = tempfile.mkdtemp()
    bare = os.path.join(base, "bus.git")
    subprocess.run(["git", "init", "--bare", "-q", bare], check=True)
    subprocess.run(["git", "-C", bare, "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
    # seed the bare repo with one commit
    seed = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", seed], check=True)
    subprocess.run(["git", "-C", seed, "checkout", "-q", "-b", "main"], check=True)
    open(os.path.join(seed, "counter.txt"), "w").write("0")
    subprocess.run(["git", "-C", seed, "add", "-A"], check=True)
    subprocess.run(["git", "-C", seed, "commit", "-q", "-m", "init"], check=True)
    subprocess.run(["git", "-C", seed, "remote", "add", "origin", bare], check=True)
    subprocess.run(["git", "-C", seed, "push", "-q", "origin", "main"], check=True)
    a = tempfile.mkdtemp()
    b = tempfile.mkdtemp()
    subprocess.run(["git", "clone", "-q", bare, a], check=True)
    subprocess.run(["git", "clone", "-q", bare, b], check=True)
    try:
        commit_bus.commit_bus(a, _edit_inc(a), "inc-a")
        commit_bus.commit_bus(b, _edit_inc(b), "inc-b")
        # pull latest into a and confirm both increments landed
        subprocess.run(["git", "-C", a, "fetch", "-q", "origin"], check=True)
        subprocess.run(["git", "-C", a, "merge", "-q", "origin/main", "--no-edit"], check=True)
        assert int(open(os.path.join(a, "counter.txt")).read()) == 2
    finally:
        _rm(base)
        _rm(seed)
        _rm(a)
        _rm(b)


if __name__ == "__main__":
    test_local_commit_succeeds()
    test_noop_returns_without_commit()
    test_remote_push_retries_on_contention()
    print("commit_bus: 3/3 passed")
