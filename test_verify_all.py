"""Self-test for verify_all.py — proves the fleet test gate is well-formed.

This is a NEW, disjoint file (no other shard owns it). It does NOT run the full
suites (that is what verify_all.py does); it asserts the gate's structure and
that a failing suite is reported as FAIL while a passing one is PASS.

Run:  python test_verify_all.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import verify_all as va


def test_suites_defined():
    assert len(va.SUITES) >= 5, "expected at least the 5 mandated suites"
    for label, cmd, cwd in va.SUITES:
        assert label and cmd and cwd
        assert os.path.isdir(cwd), f"cwd missing: {cwd}"


def test_run_suite_passing():
    # `python -c "exit(0)"` always passes
    rc, _ = va.run_suite("fake-pass", [sys.executable, "-c", "import sys;sys.exit(0)"], os.getcwd(), quiet=True)
    assert rc == 0, "a clean exit should report PASS"


def test_run_suite_failing():
    # `python -c "exit(3)"` must report FAIL
    rc, _ = va.run_suite("fake-fail", [sys.executable, "-c", "import sys;sys.exit(3)"], os.getcwd(), quiet=True)
    assert rc != 0, "a non-zero exit should report FAIL"


def test_run_suite_missing_binary():
    rc, _ = va.run_suite("fake-missing", ["this_binary_does_not_exist_xyz"], os.getcwd(), quiet=True)
    assert rc != 0, "a missing binary should report FAIL"


if __name__ == "__main__":
    checks = [test_suites_defined, test_run_suite_passing, test_run_suite_failing, test_run_suite_missing_binary]
    failed = 0
    for fn in checks:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {fn.__name__}: {e}")
    print(f"\n{len(checks) - failed}/{len(checks)} verify_all self-checks passed")
    sys.exit(1 if failed else 0)
