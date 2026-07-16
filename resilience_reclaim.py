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
import commit_bus


def main():
    coord = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
        "OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
    max_silent = int(sys.argv[2]) if len(sys.argv) > 2 else 1200
    board_p = os.path.join(coord, "board", "tasks.json")
    heartbeats = board.aggregate_heartbeats(coord).get("agents", {})
    n = board.reclaim_stale(board_p, max_age_s=max_silent, heartbeats=heartbeats)
    if n:
        # board.reclaim_stale already pushed via commit_bus; just report.
        print("reclaimed %d task(s)" % n)
    else:
        print("nothing to reclaim")


if __name__ == "__main__":
    main()
