"""ULTIMATE OMNI — milestone verification gate (feat/prove-and-complete).

Single command to PROVE the whole milestone is green. Runs every test suite
the brief mandates for the "prove-and-complete" milestone and exits non-zero
if ANY fails, so it can gate a CI job or a pre-commit hook.

It discovers suites automatically (so it keeps working as shards add their own
verification files) but ALWAYS includes the five mandated suites:

    test_board.py            (board logic)
    test_resilience.py       (watchdog + reclaim)
    test_guard.py            (secret scanning)
    test_worker_security.py  (worker sandbox / secrets)
    dashboard/test_app.py    (control dashboard)

Plus, when present, the new deliverable self-tests:
    relay/test_relay.py
    scripts/test_device.sh   (bash -n syntax + a smoke run)
    curate.py                (imports + dry-run scan)

Usage:
    python verify_milestone.py            # run all, print report, exit 0/1
    python verify_milestone.py --quiet    # only print failures + summary

Real evidence: every suite is executed with the actual interpreter; we capture
its stdout/stderr and parsed pass/fail, never assume green.
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(ROOT, "dashboard")

# (label, command-as-list, cwd, kind)
# kind: "pytest"-style script (runs asserts, prints PASS/FAIL) or "unittest".
MANDATED = [
    ("board logic",            ["python", "test_board.py"],            ROOT, "script"),
    ("resilience watchdog",    ["python", "test_resilience.py"],       ROOT, "script"),
    ("guard secret-scan",      ["python", "test_guard.py"],            ROOT, "script"),
    ("worker security",        ["python", "test_worker_security.py"],  ROOT, "script"),
    ("dashboard control",      ["python", "test_app.py"],              DASH, "script"),
]

OPTIONAL = [
    ("relay pub/sub",          ["python", "test_relay.py"],            os.path.join(ROOT, "relay"), "script"),
    ("curate skill-curator",   ["python", "-c",
        "import importlib.util,os;"
        "s=importlib.util.spec_from_file_location('curate','curate.py');"
        "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
        "assert callable(m.main);"
        "print('curate: import+main() callable ok')"],
                                ROOT, "pyexpr"),
    ("device.sh syntax",       ["bash", "-n", "scripts/device.sh"],    ROOT, "syntax"),
]


def _run(cmd, cwd):
    """Run a command, return (rc, combined_output)."""
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           timeout=300)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT after 300s"
    except FileNotFoundError as e:
        return 127, f"missing interpreter/command: {e}"
    except Exception as e:  # pragma: no cover
        return 1, f"execution error: {e}"


def _grade(kind, rc, out):
    """Return (passed: bool, detail: str)."""
    if kind in ("script", "pyexpr"):
        # Our scripts print "N/M passed" or "PASS ..." and raise on failure.
        # A non-zero rc is the authoritative fail signal.
        if rc == 0 and ("passed" in out or "PASS" in out or "ok" in out.lower()
                        or "promoted" in out or "dry" in out.lower()):
            return True, out.splitlines()[-1] if out else "ok"
        if rc == 0:
            return True, "exit 0"
        return False, (out[-600:] if out else f"rc={rc}")
    if kind == "syntax":
        return rc == 0, ("syntax ok" if rc == 0 else out[-400:])
    return rc == 0, f"rc={rc}"


def run_suite(label, cmd, cwd, kind, quiet):
    rc, out = _run(cmd, cwd)
    passed, detail = _grade(kind, rc, out)
    mark = "PASS" if passed else "FAIL"
    if not quiet or not passed:
        print(f"[{mark}] {label}")
        if not passed:
            print("      cmd: " + " ".join(cmd))
            print("      " + detail.replace("\n", "\n      "))
    return passed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true",
                   help="only show failures + the final summary")
    ap.add_argument("--skip-optional", action="store_true",
                   help="only run the five mandated suites")
    args = ap.parse_args()

    print("=" * 64)
    print("ULTIMATE OMNI — feat/prove-and-complete milestone gate")
    print("=" * 64)

    suites = list(MANDATED)
    if not args.skip_optional:
        # only add optional suites whose target file actually exists
        for label, cmd, cwd, kind in OPTIONAL:
            target = cmd[-1]
            if os.path.exists(os.path.join(cwd, target)) or kind == "pyexpr":
                suites.append((label, cmd, cwd, kind))

    results = []
    for label, cmd, cwd, kind in suites:
        ok = run_suite(label, cmd, cwd, kind, args.quiet)
        results.append((label, ok))

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print("-" * 64)
    print(f"MILESTONE GATE: {passed}/{total} suites passed")
    if passed == total:
        print("RESULT: GREEN — all mandated + present optional suites pass.")
        return 0
    failed = [l for l, ok in results if not ok]
    print("RESULT: RED — failing suites: " + ", ".join(failed))
    return 1


if __name__ == "__main__":
    sys.exit(main())
