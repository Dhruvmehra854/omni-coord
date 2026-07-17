#!/usr/bin/env python3
"""ULTIMATE OMNI — fleet-wide test orchestrator (one command, real evidence).

The whole-project brief requires that after the 20-shard build, the EXISTING
test suites still pass:

    python test_board.py          board.py task-queue logic
    python test_resilience.py     watchdog + reclaim resilience
    python test_guard.py          secret-scanner guard
    python test_worker_security.py worker-side security guards
    cd dashboard && python test_app.py   control dashboard (token-gated)

Running those by hand is error-prone across 20 parallel writers. This script
runs ALL of them as real subprocesses, captures each exit code, and prints a
single PASS/FAIL verdict. It is the gate the Manager runs before merging
`feat/prove-and-complete`.

Usage:
    python verify_all.py            # run everything, exit 0 only if all pass
    python verify_all.py --quiet    # suppress per-suite stdout, show summary only

No new imports beyond stdlib. Each suite is invoked exactly as the brief says.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DASHBOARD = os.path.join(HERE, "dashboard")

# (label, [cmd], cwd)
SUITES = [
    ("board.py task-queue",        ["python", "test_board.py"], HERE),
    ("resilience watchdog+reclaim", ["python", "test_resilience.py"], HERE),
    ("secret guard",               ["python", "test_guard.py"], HERE),
    ("worker security",            ["python", "test_worker_security.py"], HERE),
    ("dashboard control panel",    ["python", "test_app.py"], DASHBOARD),
]


def run_suite(label: str, cmd: list[str], cwd: str, quiet: bool) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except FileNotFoundError as e:
        return 1, f"missing interpreter/test: {e}"
    except subprocess.TimeoutExpired:
        return 1, "timed out (>300s)"
    out = proc.stdout.strip()
    if quiet:
        # still surface the suite's own verdict line if it prints one
        tail = out.splitlines()[-1] if out else ""
        detail = tail
    else:
        detail = out[-1500:] if len(out) > 1500 else out
    return proc.returncode, detail


def main() -> int:
    ap = argparse.ArgumentParser(description="Run all OMNI test suites.")
    ap.add_argument("--quiet", action="store_true", help="summary only")
    args = ap.parse_args()

    print("=" * 64)
    print("ULTIMATE OMNI — fleet-wide test gate")
    print("=" * 64)

    results = []
    for label, cmd, cwd in SUITES:
        rc, detail = run_suite(label, cmd, cwd, args.quiet)
        mark = "PASS" if rc == 0 else "FAIL"
        results.append((label, rc, mark))
        print(f"[{mark}] {label}")
        if not args.quiet and detail:
            for ln in detail.splitlines():
                print(f"      {ln}")
        if rc != 0:
            print(f"      cmd: {' '.join(cmd)}  (cwd={cwd})")

    passed = sum(1 for _, rc, _ in results if rc == 0)
    total = len(results)
    print("-" * 64)
    print(f"RESULT: {passed}/{total} suites passed")
    print("=" * 64)

    # any failed -> non-zero exit so CI / Manager merge gate blocks
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
