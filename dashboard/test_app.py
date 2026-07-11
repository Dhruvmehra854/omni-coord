"""Tests for the OMNI dashboard. Run: python test_app.py"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as dashboard


def _fake_env():
    d = tempfile.mkdtemp(prefix="omni_dash_")
    board = os.path.join(d, "board", "tasks.json")
    status = os.path.join(d, "agents", "status.json")
    approvals = os.path.join(d, "approvals")
    os.makedirs(os.path.dirname(board), exist_ok=True)
    os.makedirs(os.path.dirname(status), exist_ok=True)
    os.makedirs(approvals, exist_ok=True)
    json.dump({"tasks": [
        {"id": "t1", "title": "x", "status": "done", "assigned_to": "phone-1",
         "acceptance": "works"},
        {"id": "t2", "title": "y", "status": "claimed", "assigned_to": "phone-2"},
    ]}, open(board, "w"))
    json.dump({"agents": {"phone-1": {"state": "idle", "ts": 1000.0,
            "capability": "light"}}}, open(status, "w"))
    json.dump({"task": "t2", "cmd": "rm -rf /x", "decision": None},
              open(os.path.join(approvals, "phone-2.json"), "w"))
    dashboard.COORD = d
    dashboard.BOARD_P = board
    dashboard.STATUS_P = status
    return d


def test_board_route():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.get("/api/board")
    assert r.status_code == 200
    assert len(r.get_json()["tasks"]) == 2


def test_agents_route():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.get("/api/agents")
    assert r.status_code == 200
    assert "phone-1" in r.get_json()["agents"]


def test_approvals_route_filters_pending():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.get("/api/approvals")
    assert r.status_code == 200
    data = r.get_json()
    assert len(data) == 1
    assert data[0]["agent"] == "phone-2"


def test_index_renders():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.get("/")
    assert r.status_code == 200
    assert b"ULTIMATE OMNI" in r.data
    assert b"phone-1" in r.data


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        try:
            t(); print("PASS", t.__name__); passed += 1
        except Exception as e:
            print("FAIL", t.__name__, "->", repr(e)); raise
    print(f"\n{passed}/{len(tests)} passed")
