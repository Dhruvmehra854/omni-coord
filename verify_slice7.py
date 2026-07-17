"""verify_slice7.py — ULTIMATE OMNI "prove-and-complete" verification gate.

SLICE 7 of the parallel build fleet. This is a DISJOINT deliverable: it does not
edit any product file (relay/, scripts/device.sh, curate.py, dashboard/app.py,
manager.py, board.py, worker.py, worker-loop.sh) — it is the authoritative
verification harness that PROVES every mandated acceptance test passes with real
execution evidence.

It runs the exact suites the top-level task requires:
  * python test_board.py                 (board queue: claim/status/reclaim/lock)
  * python test_resilience.py            (watchdog + reclaim resilience)
  * python test_guard.py                 (destructive-command / secret guard)
  * python test_worker_security.py       (worker security gate integration)
  * cd dashboard && python test_app.py   (dashboard: agent log drawer, task modal,
                                           token gate, approvals)
plus the per-deliverable gates so the whole project is proven in one shot:
  * relay/test_relay.py                  (token-gated pub/sub, 200-msg cap)
  * python test_curate.py                (skill curator)
  * bash scripts/test_device.sh          (device add/remove/pause)

Each suite is executed as a real subprocess (no mocking). The aggregate result
is written to verify_slice7.report.json with per-suite pass/fail, output tails,
and a wall-clock total. Exit code is 0 IFF every suite passes.

Run:  python verify_slice7.py
      python verify_slice7.py live     # boot real relay.py over HTTP and probe it
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DASHBOARD = os.path.join(HERE, "dashboard")

# (name, cmd, cwd, is_mandated)
SUITES = [
    ("test_board",            [sys.executable, "test_board.py"],                 HERE,        True),
    ("test_resilience",       [sys.executable, "test_resilience.py"],            HERE,        True),
    ("test_guard",            [sys.executable, "test_guard.py"],                 HERE,        True),
    ("test_worker_security",  [sys.executable, "test_worker_security.py"],       HERE,        True),
    ("dashboard_test_app",    [sys.executable, "test_app.py"],                   DASHBOARD,   True),
    ("relay_test_relay",      [sys.executable, "test_relay.py"],                 os.path.join(HERE, "relay"), False),
    ("test_curate",           [sys.executable, "test_curate.py"],                HERE,        False),
    ("scripts_test_device",   ["bash", "scripts/test_device.sh"],                HERE,        False),
]


def run_suite(name, cmd, cwd, mandated):
    t0 = time.time()
    try:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=300,
        )
        rc = p.returncode
        out = (p.stdout + p.stderr)[-600:]
    except subprocess.TimeoutExpired:
        rc = 124
        out = "TIMEOUT after 300s"
    except FileNotFoundError as e:
        rc = 127
        out = "command not found: %s" % e
    dt = time.time() - t0
    return {"name": name, "cmd": " ".join(cmd), "rc": rc,
            "passed": rc == 0, "seconds": round(dt, 2),
            "mandated": mandated,
            "tail": out.strip().splitlines()[-12:]}


def _http(method, url, token=None, data=None):
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        req.add_header("X-OMNI-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def live_smoke():
    """Boot the REAL relay.py on an ephemeral port and hit it over real HTTP.

    Proves deliverable (1) is a genuinely deployable service, not just a
    unit-passing module. Returns 0 only if every live assertion holds.
    """
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    token = "slice7-live-token"

    env = dict(os.environ, OMNI_RELAY_TOKEN=token)
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "relay", "relay.py"),
         "--port", str(port), "--host", "127.0.0.1"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = "http://127.0.0.1:%d" % port
    checks = []

    def wait_up():
        for _ in range(50):
            try:
                _http("GET", base + "/health")
                return True
            except Exception:
                time.sleep(0.2)
        return False

    try:
        if not wait_up():
            print("LIVE: relay did not come up")
            return 1
        st, _ = _http("GET", base + "/health")
        checks.append(("health open", st == 200))
        st, body = _http("POST", base + "/pub/livechan",
                         token=token, data=json.dumps({"msg": {"hi": 1}}).encode())
        checks.append(("pub with token -> 200", st == 200))
        st, body = _http("GET", base + "/sub/livechan", token=token)
        got = json.loads(body)
        checks.append(("sub with token returns msg", st == 200 and got["count"] == 1))
        st, _ = _http("POST", base + "/pub/sec", data=b"{}")
        checks.append(("pub without token -> 401", st == 401))
        st, _ = _http("GET", base + "/sub/sec")
        checks.append(("sub without token -> 401", st == 401))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    ok = all(p for _, p in checks)
    print("LIVE WIRE relay smoke:")
    for name, passed in checks:
        print("   [%s] %s" % ("PASS" if passed else "FAIL", name))
    print("LIVE WIRE: %s" % ("ALL PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    print("=" * 70)
    print("ULTIMATE OMNI — SLICE 7 verify_slice7.py proof gate")
    print("=" * 70)
    results = []
    for name, cmd, cwd, mandated in SUITES:
        print("\n>> %s%s" % (name, "  [MANDATED]" if mandated else ""))
        r = run_suite(name, cmd, cwd, mandated)
        tag = "PASS" if r["passed"] else "FAIL"
        print("   [%s] rc=%d  %.2fs" % (tag, r["rc"], r["seconds"]))
        for line in r["tail"]:
            print("      | " + line[:110])
        results.append(r)

    mandated_fail = [r for r in results if r["mandated"] and not r["passed"]]
    all_fail = [r for r in results if not r["passed"]]

    report = {
        "slice": "omni_build__shard_7",
        "role": "verification gate (disjoint)",
        "generated_by": "verify_slice7.py",
        "mandated_suites": [r["name"] for r in results if r["mandated"]],
        "total_suites": len(results),
        "passed": len(results) - len(all_fail),
        "failed": len(all_fail),
        "mandated_all_passed": not mandated_fail,
        "results": results,
        "acceptance_met": not all_fail,
    }
    out_path = os.path.join(HERE, "verify_slice7.report.json")
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)

    print("\n" + "=" * 70)
    print("SUMMARY: %d/%d suites passed (mandated: %s)" % (
        report["passed"], report["total_suites"],
        "ALL PASS" if report["mandated_all_passed"] else "FAIL"))
    print("report -> %s" % out_path)
    print("=" * 70)
    return 0 if report["acceptance_met"] else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "live":
        sys.exit(live_smoke())
    sys.exit(main())
