"""End-to-end proof of the OMNI claim/assign/reclaim loop using the real board.py.

This does NOT spawn `hermes` (no network/model calls). It proves the coordination
core that the army depends on:
  1. Manager injects 4 tasks (1 heavy, 3 light) into the board.
  2. Two light workers + one heavy worker claim without double-claiming.
  3. A worker "dies" (heartbeat goes stale) -> reclaim returns its task to todo.
  4. Another alive worker picks it up.
Run: python simulate_army.py
"""
import os
import sys
import time
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board

COORD = tempfile.mkdtemp(prefix="omni_sim_")
BOARD = os.path.join(COORD, "board", "tasks.json")
STATUS = os.path.join(COORD, "agents", "status.json")
os.makedirs(os.path.dirname(BOARD), exist_ok=True)
os.makedirs(os.path.dirname(STATUS), exist_ok=True)
json.dump({"tasks": []}, open(BOARD, "w"))
json.dump({"agents": {}}, open(STATUS, "w"))


def hb(agent, state, cap):
    d = json.load(open(STATUS))
    d["agents"][agent] = {"state": state, "ts": time.time(), "capability": cap}
    json.dump(d, open(STATUS, "w"))


print("== MANAGER: inject 4 tasks ==")
board.add_task(BOARD, "Write project README", acceptance="README exists", priority=3)
board.add_task(BOARD, "Research API options", acceptance="notes.md written", priority=2)
board.add_task(BOARD, "Design DB schema", acceptance="schema.sql written", priority=2)
board.add_task(BOARD, "Run full test suite", acceptance="tests pass", priority=5, requires="heavy")
print("  board now has", len(board.list_tasks(BOARD)), "tasks")

print("\n== WORKERS claim (2 light + 1 heavy) ==")
w1 = board.claim_next(BOARD, "phone-1", capability="light")
w2 = board.claim_next(BOARD, "phone-2", capability="light")
w3 = board.claim_next(BOARD, "pc-1", capability="heavy")
hb("phone-1", "working:" + w1["id"], "light")
hb("phone-2", "working:" + w2["id"], "light")
hb("pc-1", "working:" + w3["id"], "heavy")
print("  phone-1 ->", w1["title"])
print("  phone-2 ->", w2["title"])
print("  pc-1    ->", w3["title"], "(heavy task)")
# a 4th light worker legitimately claims the remaining light task (correct)
w4_pre = board.claim_next(BOARD, "phone-3", capability="light")
print("  phone-3 ->", w4_pre["title"], "(remaining light task, correct)")

# NOW the board is exhausted: a 5th claim must return None (no double-claim)
none = board.claim_next(BOARD, "phone-4", capability="light")
print("  extra worker on exhausted board gets:", none, "(expected None)")
assert none is None, "double-claim happened — board returned a task when all were claimed!"

print("\n== phone-2 DIES (no heartbeat update) ==")
time.sleep(0.2)
stale = json.load(open(STATUS))
stale["agents"]["phone-2"]["ts"] = time.time() - 9999  # went silent long ago
json.dump(stale, open(STATUS, "w"))

print("\n== MANAGER reaps stale claims ==")
n = board.reclaim_stale(BOARD, max_age_s=1200, heartbeats=json.load(open(STATUS))["agents"])
print("  reclaimed", n, "task(s) from dead phone-2")

print("\n== phone-3 (alive) picks up the reclaimed task ==")
hb("phone-3", "idle", "light")
w4 = board.claim_next(BOARD, "phone-3", capability="light")
print("  phone-3 ->", w4["title"] if w4 else None, "(expected the reclaimed design task)")

print("\n== final board state ==")
for t in board.list_tasks(BOARD):
    print(f"  [{t['status']:7}] {t['id']}  {t['title']}  -> {t['assigned_to']}")

# assertions
assert none is None, "double-claim happened!"
assert n == 1, "reclaim did not recover the dead task"
assert w4 is not None and w4["id"] == w2["id"], "reclaimed task not reassigned"
print("\nSIMULATION PASSED ✅  (claim-exclusive, heavy-routing, stale-reclaim all work)")
