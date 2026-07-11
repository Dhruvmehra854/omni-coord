"""OMNI resilience: reclaim stale tasks back to the pool.

Run by a Manager cron every ~10m. Reads agents/status.json; any task claimed by
an agent silent > MAX_SILENT_S (default 1200s) is released to todo so an alive
worker can take it. Commits + pushes omni-coord.
Usage: python resilience_reclaim.py COORD [MAX_SILENT_S]
"""
import sys
import os
import json
import subprocess

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import board


def main():
    coord = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
        "OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
    max_silent = int(sys.argv[2]) if len(sys.argv) > 2 else 1200
    board_p = os.path.join(coord, "board", "tasks.json")
    status_p = os.path.join(coord, "agents", "status.json")
    heartbeats = json.load(open(status_p)).get("agents", {}) if os.path.exists(status_p) else {}
    n = board.reclaim_stale(board_p, max_age_s=max_silent, heartbeats=heartbeats)
    if n:
        subprocess.run(["git", "-C", coord, "add", "-A"], stdout=subprocess.DEVNULL)
        subprocess.run(["git", "-C", coord, "commit", "-m", f"reclaim {n} stale task(s)"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "-C", coord, "push", "-q"], stdout=subprocess.DEVNULL)
        print(f"reclaimed {n} task(s)")
    else:
        print("nothing to reclaim")


if __name__ == "__main__":
    main()
