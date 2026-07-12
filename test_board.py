"""Unit tests for board.py — run: python test_board.py"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board


def _fresh():
    d = tempfile.mkdtemp()
    return os.path.join(d, "tasks.json")


def test_add_and_list():
    p = _fresh()
    tid = board.add_task(p, "do x", acceptance="x works", priority=2)
    tasks = board.list_tasks(p)
    assert len(tasks) == 1
    assert tasks[0]["id"] == tid
    assert tasks[0]["status"] == "todo"
    assert tasks[0]["branch"] == "feat/" + tid


def test_claim_is_exclusive_across_workers():
    p = _fresh()
    board.add_task(p, "t1")
    board.add_task(p, "t2")
    c1 = board.claim_next(p, "workerA")      # claims t1 (first inserted)
    c2 = board.claim_next(p, "workerB")      # must get t2, not t1
    assert c1["id"] != c2["id"]
    assert c1["assigned_to"] == "workerA"
    assert c2["assigned_to"] == "workerB"
    assert board.claim_next(p, "workerC") is None  # nothing left


def test_claim_skips_heavy_unless_capable():
    p = _fresh()
    board.add_task(p, "light")                       # default priority 1
    board.add_task(p, "heavy", requires="heavy")     # priority 1
    # light worker can only claim the light one first
    c = board.claim_next(p, "phone1", capability="light")
    assert c["requires"] != "heavy"
    # heavy worker claims the heavy one
    c2 = board.claim_next(p, "pc1", capability="heavy")
    assert c2["requires"] == "heavy"


def test_set_status_persists():
    p = _fresh()
    tid = board.add_task(p, "x")
    board.claim_next(p, "w")
    board.set_status(p, tid, "done")
    assert json.load(open(p))["tasks"][0]["status"] == "done"


def test_reclaim_returns_stale_claim_to_todo():
    p = _fresh()
    tid = board.add_task(p, "x")
    board.claim_next(p, "ghost")
    # ghost's heartbeat is 2h old -> reclaim
    now = 1000000.0
    hb = {"ghost": {"ts": now - 8000}}   # 8000s > 1200s default
    n = board.reclaim_stale(p, max_age_s=1200, heartbeats=hb)
    assert n == 1
    assert board.list_tasks(p, status="todo")[0]["id"] == tid
    # and it's claimable again
    assert board.claim_next(p, "rescuer")["id"] == tid


def test_audit_log_is_append_only():
    import time as _t
    coord = tempfile.mkdtemp()
    board.audit_log(coord, "approval_approved", {"agent": "a1", "task": "t1"})
    board.audit_log(coord, "security_block", {"agent": "a2", "task": "t2", "reason": "rm -rf"})
    log = open(os.path.join(coord, "audit.log")).read().strip().splitlines()
    assert len(log) == 2
    e0, e1 = json.loads(log[0]), json.loads(log[1])
    assert e0["kind"] == "approval_approved" and e0["data"]["agent"] == "a1"
    assert e1["kind"] == "security_block" and "rm -rf" in e1["data"]["reason"]
    # each line is a complete JSON object; nothing is overwritten
    assert all(json.loads(line) for line in log)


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
