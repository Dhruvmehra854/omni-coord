"""Tests for OMNI resilience: watchdog (dead/crashed alerts) and reclaim
(stale claimed tasks released back to the pool). Proves the README claim that
resilience is "both tested" — for real this time.

Run:  python test_resilience.py
"""
import os
import sys
import json
import time
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board
import resilience_watchdog as watchdog
import resilience_reclaim as reclaim


def _env():
    d = tempfile.mkdtemp(prefix="omni_res_")
    board_p = os.path.join(d, "board", "tasks.json")
    status_p = os.path.join(d, "agents", "status.json")
    os.makedirs(os.path.join(d, "board"), exist_ok=True)
    os.makedirs(os.path.join(d, "agents"), exist_ok=True)
    json.dump({"tasks": []}, open(board_p, "w"))
    json.dump({"agents": {}}, open(status_p, "w"))
    return d, board_p, status_p


def _run(mod, coord, *argv):
    """Invoke a module's main() the way the cron does: via sys.argv + env."""
    import importlib
    saved_argv = sys.argv
    saved_env = os.environ.get("OMNI_COORD")
    sys.argv = ["x"] + list(argv)
    os.environ["OMNI_COORD"] = coord
    try:
        return mod.main()
    finally:
        sys.argv = saved_argv
        if saved_env is None:
            os.environ.pop("OMNI_COORD", None)
        else:
            os.environ["OMNI_COORD"] = saved_env


def test_watchdog_alive():
    d, board_p, status_p = _env()
    json.dump({"agents": {
        "phone-1": {"state": "idle", "ts": time.time(), "capability": "light"},
    }}, open(status_p, "w"))
    rc = _run(watchdog, d)
    assert rc == 0, "all agents alive -> rc 0"


def test_watchdog_silent_agent():
    d, board_p, status_p = _env()
    json.dump({"agents": {
        "phone-1": {"state": "idle", "ts": time.time() - 2000, "capability": "light"},
    }}, open(status_p, "w"))
    rc = _run(watchdog, d)
    assert rc == 1, "silent agent -> rc 1 (alert)"
    assert "phone-1" in _watchdog_msg(watchdog, d)


def test_watchdog_crashed_agent():
    d, board_p, status_p = _env()
    json.dump({"agents": {
        "phone-2": {"state": "crash", "ts": time.time(), "capability": "light"},
    }}, open(status_p, "w"))
    rc = _run(watchdog, d)
    assert rc == 1
    assert "CRASHED" in _watchdog_msg(watchdog, d)


def _watchdog_msg(mod, d):
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _run(mod, d)
    return buf.getvalue()


def test_reclaim_releases_stale_claimed():
    d, board_p, status_p = _env()
    tid = board.add_task(board_p, "stale task", acceptance="x")
    board.claim_next(board_p, "phone-1", capability="light")
    json.dump({"agents": {
        "phone-1": {"state": "working:" + tid, "ts": time.time() - 2000,
                    "capability": "light"},
    }}, open(status_p, "w"))
    n = board.reclaim_stale(board_p, max_age_s=1200,
                            heartbeats=json.load(open(status_p))["agents"])
    assert n == 1, "one stale claimed task reclaimed"
    data = json.load(open(board_p))
    t = next(t for t in data["tasks"] if t["id"] == tid)
    assert t["status"] == "todo" and t["assigned_to"] is None


def test_reclaim_keeps_alive_worker_task():
    d, board_p, status_p = _env()
    tid = board.add_task(board_p, "live task", acceptance="x")
    board.claim_next(board_p, "phone-1", capability="light")
    json.dump({"agents": {
        "phone-1": {"state": "working:" + tid, "ts": time.time() - 30,
                    "capability": "light"},
    }}, open(status_p, "w"))
    n = board.reclaim_stale(board_p, max_age_s=1200,
                            heartbeats=json.load(open(status_p))["agents"])
    assert n == 0, "alive worker keeps its task"
    t = next(t for t in json.load(open(board_p))["tasks"] if t["id"] == tid)
    assert t["status"] == "claimed"


def test_reclaim_cli_entrypoint():
    d, board_p, status_p = _env()
    tid = board.add_task(board_p, "cli stale", acceptance="x")
    board.claim_next(board_p, "phone-9", capability="light")
    json.dump({"agents": {
        "phone-9": {"state": "working:" + tid, "ts": time.time() - 3000,
                    "capability": "light"},
    }}, open(status_p, "w"))
    _run(reclaim, d, d, "1200")
    t = next(t for t in json.load(open(board_p))["tasks"] if t["id"] == tid)
    assert t["status"] == "todo"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
            passed += 1
        except Exception as e:
            print("FAIL", t.__name__, "->", repr(e))
            raise
    print(f"\n{passed}/{len(tests)} passed")
