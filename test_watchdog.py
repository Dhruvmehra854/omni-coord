"""Quick standalone test for the watchdog using an isolated status file."""
import os
import sys
import time
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resilience_watchdog as wd

TMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_wdtest")
os.makedirs(os.path.join(TMP, "agents"), exist_ok=True)
st = {"agents": {
    "phone-1": {"state": "idle", "ts": time.time(), "capability": "light"},
    "phone-2": {"state": "working:tX", "ts": time.time() - 9999, "capability": "light"},
    "phone-3": {"state": "crash", "ts": time.time() - 10, "capability": "light"},
}}
json.dump(st, open(os.path.join(TMP, "agents", "status.json"), "w"))

sys.argv = ["prog", TMP]
rc = wd.main()
assert rc == 1, "watchdog should report down agents"
print("\nWATCHDOG TEST PASSED (detected phone-2 silent + phone-3 crash)")
