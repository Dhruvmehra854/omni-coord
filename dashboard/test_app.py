"""Tests for the ULTIMATE OMNI control dashboard.

Run:  python test_app.py

Covers read routes (board/agents/approvals) AND the new control routes
(add task, approve/deny, pause/resume) — proving the dashboard is a real
control surface, not just a viewer.
"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Make board.py (parent repo) importable for the dashboard under test.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# SECURITY: dashboard requires OMNI_DASHBOARD_TOKEN. Set it before import.
os.environ["OMNI_DASHBOARD_TOKEN"] = "test-token-123"
import app as dashboard


TOKEN = "test-token-123"


def _fake_env():
    d = tempfile.mkdtemp(prefix="omni_dash_")
    board = os.path.join(d, "board", "tasks.json")
    approvals = os.path.join(d, "approvals")
    control = os.path.join(d, "control")
    os.makedirs(os.path.dirname(board), exist_ok=True)
    os.makedirs(os.path.join(d, "agents"), exist_ok=True)
    os.makedirs(approvals, exist_ok=True)
    os.makedirs(control, exist_ok=True)
    json.dump({"tasks": [
        {"id": "t1", "title": "x", "status": "done", "assigned_to": "phone-1",
         "acceptance": "works"},
        {"id": "t2", "title": "y", "status": "claimed", "assigned_to": "phone-2"},
    ]}, open(board, "w"))
    # FIX: write a per-agent heartbeat file (agents/phone-1.json), which is
    # what heartbeat.py actually produces and what aggregate_heartbeats() reads.
    # The legacy single agents/status.json is no longer used by the engine.
    json.dump({"state": "idle", "ts": 1000.0, "capability": "light"},
              open(os.path.join(d, "agents", "phone-1.json"), "w"))
    json.dump({"task": "t2", "cmd": "rm -rf /x", "decision": None},
              open(os.path.join(approvals, "phone-2.json"), "w"))
    dashboard.COORD = d
    dashboard.BOARD_P = board
    dashboard.APPROVALS_DIR = approvals
    dashboard.CONTROL_P = os.path.join(control, "paused.json")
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
    # SPA shell loads with brand + control affordances. Live data is fetched
    # client-side via /api/* (covered by the route tests above).
    assert b"ULTIMATE OMNI" in r.data
    assert b"/api/agents" in r.data
    assert b"New Task" in r.data


def test_add_task_via_api():
    d = _fake_env()
    c = dashboard.app.test_client()
    r = c.post("/api/task", json={"title": "real work", "priority": 2},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    # board persisted the new task
    board = json.load(open(dashboard.BOARD_P))
    assert any(t["title"] == "real work" for t in board["tasks"])
    assert board["tasks"][-1]["status"] == "todo"


def test_add_task_rejects_empty():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.post("/api/task", json={"title": ""}, headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 400


def test_control_requires_token():
    _fake_env()
    c = dashboard.app.test_client()
    # no token -> 401, and nothing happens
    r = c.post("/api/task", json={"title": "intruder work"})
    assert r.status_code == 401
    r2 = c.post("/api/approval", json={"agent": "phone-2", "decision": "approve"})
    assert r2.status_code == 401
    r3 = c.post("/api/agent/phone-1/pause")
    assert r3.status_code == 401


def test_approval_approve():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.post("/api/approval", json={"agent": "phone-2", "decision": "approve"},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200 and r.get_json()["ok"]
    d = json.load(open(os.path.join(dashboard.APPROVALS_DIR, "phone-2.json")))
    assert d["decision"] == "approved"


def test_approval_deny():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.post("/api/approval", json={"agent": "phone-2", "decision": "deny"},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200
    d = json.load(open(os.path.join(dashboard.APPROVALS_DIR, "phone-2.json")))
    assert d["decision"] == "denied"


def test_pause_resume_agent():
    _fake_env()
    c = dashboard.app.test_client()
    r = c.post("/api/agent/phone-1/pause", headers={"X-OMNI-Token": TOKEN})
    assert r.get_json()["ok"] and "phone-1" in r.get_json()["paused"]
    r2 = c.post("/api/agent/phone-1/resume", headers={"X-OMNI-Token": TOKEN})
    assert r2.get_json()["ok"] and "phone-1" not in r2.get_json()["paused"]


def test_agent_log_route():
    d = _fake_env()
    c = dashboard.app.test_client()
    # seed an agent heartbeat file with a last_task + a worker-appended log[] list
    agent_file = os.path.join(d, "agents", "phone-1.json")
    data = json.load(open(agent_file))
    data["last_task"] = "t1"
    data["log"] = [
        {"ts": 1000.0, "msg": "claimed t1"},
        {"ts": 1010.0, "msg": "done t1"},
    ]
    json.dump(data, open(agent_file, "w"))
    r = c.get("/api/agents/phone-1/log")
    assert r.status_code == 200
    j = r.get_json()
    # top-level contract used by the drawer
    assert j["ok"] and j["exists"] and j["aid"] == "phone-1"
    assert j["last_task"] == "t1"
    # the heartbeat record (and any worker-appended log[] list) is carried through
    assert isinstance(j["log"], dict) and j["log"]["last_task"] == "t1"
    assert j["log"]["log"][0]["msg"] == "claimed t1"
    # missing agent -> 404 with exists=False + empty log (drawer degrades gracefully)
    r2 = c.get("/api/agents/nope/log")
    assert r2.status_code == 404
    assert r2.get_json()["exists"] is False
    assert r2.get_json()["log"] == []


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
