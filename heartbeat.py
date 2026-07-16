"""Worker heartbeat writer. Called by the worker loop every ~30s and on crash.

Usage: python heartbeat.py AGENT_ID STATE COORD
  AGENT_ID : unique per device (hostname + random)
  STATE    : idle | working:<taskid> | crash
  COORD    : path to omni-coord clone (contains agents/<agent_id>.json)

Each device writes its OWN agents/<agent_id>.json so two devices never
overwrite each other's heartbeat (the old single agents/status.json caused
push wars across 8 phones). The file is committed+pushed through commit_bus.
"""
import sys
import os
import time
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commit_bus


def _write(coord, agent, state):
    agents_dir = os.path.join(coord, "agents")
    os.makedirs(agents_dir, exist_ok=True)
    p = os.path.join(agents_dir, agent + ".json")
    data = {
        "state": state,
        "ts": time.time(),
        "capability": "heavy" if os.path.exists(
            os.path.expanduser("~/.hermes/omni/capability_heavy")) else "light",
    }
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p)  # atomic; this device owns this file


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("usage: heartbeat.py AGENT_ID STATE COORD")
        sys.exit(2)
    agent, state, coord = sys.argv[1], sys.argv[2], sys.argv[3]
    # write the file locally first, then push it via the bus
    try:
        _write(coord, agent, state)
        commit_bus.commit_bus(coord, lambda: True, "hb %s" % agent)
    except Exception as e:
        # heartbeat is best-effort: never crash the worker over it
        sys.stderr.write("heartbeat push failed: %r\n" % e)
