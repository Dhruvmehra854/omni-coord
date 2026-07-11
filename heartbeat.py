"""Worker heartbeat writer. Called by the worker loop every ~30s and on crash.

Usage: python heartbeat.py AGENT_ID STATE COORD
  AGENT_ID : unique per device (hostname + random)
  STATE    : idle | working:<taskid> | crash
  COORD    : path to omni-coord clone (contains agents/status.json)
Commits + pushes the heartbeat so the Manager (and dashboard) see it.
"""
import sys
import os
import time
import json
import subprocess


def _write(coord, agent, state):
    p = os.path.join(coord, "agents", "status.json")
    data = json.load(open(p)) if os.path.exists(p) else {"agents": {}}
    data.setdefault("agents", {})
    data["agents"][agent] = {
        "state": state,
        "ts": time.time(),
        "capability": "heavy" if os.path.exists(
            os.path.expanduser("~/.hermes/omni/capability_heavy")) else "light",
    }
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p)


def _push(coord, agent):
    subprocess.run(["git", "-C", coord, "add", "-A"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["git", "-C", coord, "commit", "-m", "hb " + agent],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["git", "-C", coord, "push", "-q"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("usage: heartbeat.py AGENT_ID STATE COORD")
        sys.exit(2)
    agent, state, coord = sys.argv[1], sys.argv[2], sys.argv[3]
    _write(coord, agent, state)
    _push(coord, agent)
