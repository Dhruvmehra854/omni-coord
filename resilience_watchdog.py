"""OMNI resilience: watchdog — alert when agents go silent or crash.

Run by a Manager cron every ~15m. Compares each agent's last heartbeat age
against MAX_SILENT_S (default 1500s). Prints/returns a list of dead/crashed
agents. When wired to Telegram (Manager cron --deliver telegram), the printed
text is delivered to you. Exit code 1 if any agent is down (so it's easy to spot).
Usage: python resilience_watchdog.py COORD [MAX_SILENT_S]
"""
import sys
import os
import time

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import board


def main():
    coord = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
        "OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
    max_silent = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
    # FIX: read per-agent heartbeat files (agents/<id>.json), NOT the old
    # single agents/status.json which is never written by the current engine.
    # board.aggregate_heartbeats() is the same function the reclaim path uses,
    # so the watchdog and reclaimer never disagree about who is alive.
    agents = board.aggregate_heartbeats(coord).get("agents", {})
    now = time.time()
    down = []
    for name, info in agents.items():
        age = now - info.get("ts", 0)
        state = info.get("state", "idle")
        if state == "crash":
            down.append(f"{name} CRASHED")
        elif age > max_silent:
            down.append(f"{name} silent {int(age)}s ({state})")
    if down:
        msg = "OMNI ALERT: " + "; ".join(down)
        print(msg)
        return 1
    print(f"all {len(agents)} agent(s) alive")
    return 0


if __name__ == "__main__":
    sys.exit(main())
