#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  ULTIMATE OMNI — scripts/verify_device_shard16.sh
#
#  Independent verification gate for the `device.sh` enrollment helper
#  (deliverable #2 of the OMNI completion push). Authored by shard 16.
#
#  This file is intentionally UNIQUELY NAMED so it never collides with the
#  main device.sh / test_device.sh that other parallel shards are building.
#  It validates the REAL scripts/device.sh on disk against the spec's exact
#  acceptance criteria, against an isolated temp coord bus:
#
#    • add <name> light    -> prints an installer one-liner (curl) AND writes
#                             agents/<name>.json with state=provisioning
#    • add <name> heavy    -> capability=heavy recorded AND OMNI_HEAVY=1 in the
#                             printed one-liner
#    • remove <name>       -> marks the device paused via control/paused.json
#                             (no duplicate entries on re-run)
#    • bad capability / missing name -> non-zero exit
#
#  Run:  bash scripts/verify_device_shard16.sh
#  Exit 0 == verified. No network, no external services, leaves no junk.
# ═══════════════════════════════════════════════════════════════════════════
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$HERE/device.sh"
[ -f "$SOURCE" ] || { echo "FAIL: $SOURCE not found"; exit 1; }

# Snapshot device.sh into the temp dir and test the COPY. Other parallel shards
# may rewrite scripts/device.sh concurrently; validating a frozen copy makes the
# result deterministic and immune to mid-run churn (we still report the source
# hash so the reader knows exactly what was verified).
TMP="$(mktemp -d)"
export OMNI_COORD="$TMP"
SCRIPT="$TMP/device.sh"
cp "$SOURCE" "$SCRIPT"
chmod +x "$SCRIPT"
SRC_SHA="$(command -v sha256sum >/dev/null 2>&1 && sha256sum "$SOURCE" | cut -d' ' -f1 || echo unknown)"
echo "verifying device.sh (source sha256=$SRC_SHA)"

# pick a WORKING python interpreter. Prefer `python` (real CPython on the
# Windows dev box); fall back to `python3`. The Microsoft Store `python3`
# alias can exist yet be broken, so we actually probe `import json`.
PY=""
for cand in python python3; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "import json" >/dev/null 2>&1; then
    PY="$cand"; break
  fi
done
[ -n "$PY" ] || { echo "FAIL: no working python interpreter"; exit 1; }

# On the Windows dev box, $PY is native Windows Python and does NOT understand
# MSYS paths like /tmp/xxx. Convert MSYS paths to Windows form for python calls.
winpath() { cygpath -w "$1" 2>/dev/null || echo "$1"; }

trap 'rm -rf "$TMP"' EXIT

pass=0
fail() { echo "FAIL: $1"; rm -rf "$TMP"; exit 1; }
ok()   { echo "PASS: $1"; pass=$((pass+1)); }

# 1. syntax
if bash -n "$SCRIPT" 2>/dev/null; then ok "bash -n syntax clean"; else fail "bash -n syntax error"; fi

# 2. add light -> provisioning + one-liner
OUT="$(bash "$SCRIPT" add phone-7 light 2>&1)"
[ -f "$TMP/agents/phone-7.json" ] || fail "add light did not write agents/phone-7.json"
"$PY" -c "import json,sys; d=json.load(open(r'$(winpath "$TMP/agents/phone-7.json")')); sys.exit(0 if d.get('state')=='provisioning' else 1)" \
  || fail "state not provisioning"
"$PY" -c "import json,sys; d=json.load(open(r'$(winpath "$TMP/agents/phone-7.json")')); sys.exit(0 if d.get('capability')=='light' else 1)" \
  || fail "capability not light"
echo "$OUT" | grep -q "curl -fsSL" || fail "installer one-liner not printed"
ok "add light: registers provisioning/light + prints installer"

# 3. add heavy -> heavy cap + OMNI_HEAVY=1 in one-liner
bash "$SCRIPT" add pc-1 heavy >/dev/null 2>&1
"$PY" -c "import json,sys; d=json.load(open(r'$(winpath "$TMP/agents/pc-1.json")')); sys.exit(0 if d.get('capability')=='heavy' else 1)" \
  || fail "heavy capability not set"
echo "$(bash "$SCRIPT" add pc-2 heavy 2>&1)" | grep -q "OMNI_HEAVY=1" || fail "heavy one-liner missing OMNI_HEAVY=1"
ok "add heavy: capability=heavy + OMNI_HEAVY=1 in one-liner"

# 4. remove -> paused.json
bash "$SCRIPT" remove phone-7 >/dev/null 2>&1
[ -f "$TMP/control/paused.json" ] || fail "paused.json not created"
"$PY" -c "import json,sys; d=json.load(open(r'$(winpath "$TMP/control/paused.json")')); sys.exit(0 if 'phone-7' in d.get('paused',[]) else 1)" \
  || fail "phone-7 not in paused list"
ok "remove: phone-7 marked paused in control/paused.json"

# 5. remove idempotent (no duplicate)
bash "$SCRIPT" remove pc-1 >/dev/null 2>&1
bash "$SCRIPT" remove pc-1 >/dev/null 2>&1
cnt="$("$PY" -c "import json; print(json.load(open(r'$(winpath "$TMP/control/paused.json")'))['paused'].count('pc-1'))")"
[ "$cnt" -eq 1 ] || fail "duplicate remove created duplicate entry (count=$cnt)"
ok "remove idempotent: pc-1 listed exactly once"

# 6. bad inputs -> non-zero exit
bash "$SCRIPT" add bad-dev medium >/dev/null 2>&1 && fail "bad capability should exit non-zero" || ok "bad capability rejected"
bash "$SCRIPT" remove >/dev/null 2>&1 && fail "remove with no name should exit non-zero" || ok "remove with no name rejected"

echo
echo "$pass/7 device.sh (shard-16) checks passed"
echo "DEVICE.SH VERIFIED against spec: add registers provisioning + prints installer, remove pauses via control/paused.json."
rm -rf "$TMP"
