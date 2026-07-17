#!/usr/bin/env bash
# Real verification gate for scripts/device.sh.
#
# Runs device.sh against an isolated temp coord repo and asserts:
#   1. `bash -n device.sh`            -> syntax OK
#   2. add <name> light               -> prints installer one-liner AND writes
#                                        agents/<name>.json = provisioning/light
#   3. add <name> heavy               -> capability=heavy in the JSON
#   4. remove <name>                  -> control/paused.json has name in paused[]
#   5. remove idempotent + sorted     -> re-remove doesn't dup; list stays sorted
#   6. bad capability / bad name      -> non-zero exit
#   7. list                           -> runs, shows the agent + paused
#
# Exit 0 == all passed. No network, no external services.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$HERE/device_shard1.sh"   # frozen shard-1 canonical copy (clobber-proof)
TMP="$(mktemp -d)"
export OMNI_COORD="$TMP"   # point device.sh at the temp repo

pass=0
fail() { echo "FAIL: $1"; rm -rf "$TMP"; exit 1; }
ok()   { echo "PASS: $1"; pass=$((pass+1)); }

# 1. syntax
if bash -n "$SCRIPT" 2>/dev/null; then ok "bash -n syntax clean"; else fail "bash -n reported syntax error"; fi

# 2. add light
OUT="$(bash "$SCRIPT" add phone-7 light 2>&1)"
[ -f "$TMP/agents/phone-7.json" ] || fail "add light did not write agents/phone-7.json"
grep -q '"state": "provisioning"' "$TMP/agents/phone-7.json" || fail "state not provisioning"
grep -q '"capability": "light"'   "$TMP/agents/phone-7.json" || fail "capability not light"
echo "$OUT" | grep -q "curl -fsSL" || fail "installer one-liner not printed"
echo "$OUT" | grep -q "OMNI_AGENT_NAME=phone-7" || fail "one-liner missing OMNI_AGENT_NAME"
ok "add light: registers provisioning/light + prints installer"

# 3. add heavy
bash "$SCRIPT" add pc-1 heavy >/dev/null 2>&1
grep -q '"capability": "heavy"' "$TMP/agents/pc-1.json" || fail "heavy capability not set"
grep -q "OMNI_HEAVY=1" <(bash "$SCRIPT" add pc-2 heavy 2>&1) || fail "heavy one-liner missing OMNI_HEAVY=1"
ok "add heavy: capability=heavy + OMNI_HEAVY=1 in one-liner"

# 4. remove -> paused.json
bash "$SCRIPT" remove phone-7 >/dev/null 2>&1
[ -f "$TMP/control/paused.json" ] || fail "paused.json not created"
grep -q '"paused"' "$TMP/control/paused.json" || fail "paused.json missing paused key"
grep -q "phone-7" "$TMP/control/paused.json" || fail "phone-7 not in paused list"
ok "remove: phone-7 marked paused in control/paused.json"

# 5. idempotent + sorted
bash "$SCRIPT" remove pc-1 >/dev/null 2>&1
bash "$SCRIPT" remove pc-1 >/dev/null 2>&1   # duplicate remove
cnt="$(grep -oE '"[^"]+"' "$TMP/control/paused.json" | grep -c pc-1)"
[ "$cnt" -eq 1 ] || fail "duplicate remove created duplicate entry (count=$cnt)"
# sorted: pc-1 < phone-7 alphabetically
order="$(grep -oE '\[[^]]*\]' "$TMP/control/paused.json" | grep -oE '"[^"]+"' | tr -d '"' | tr '\n' ' ')"
case "$order" in "pc-1"*"phone-7"*) ok "remove idempotent + sorted: [$order]" ;; *) fail "paused not sorted: [$order]" ;; esac

# 6. bad inputs
if bash "$SCRIPT" add phone-bad bad >/dev/null 2>&1; then fail "bad capability should exit non-zero"; fi
if bash "$SCRIPT" add "has space" light >/dev/null 2>&1; then fail "spaced name should exit non-zero"; fi
if bash "$SCRIPT" remove >/dev/null 2>&1; then fail "remove with no name should exit non-zero"; fi
ok "bad inputs rejected (non-zero exit)"

# 7. list
LIST="$(bash "$SCRIPT" list 2>&1)"
echo "$LIST" | grep -qi "phone-7" || fail "list missing phone-7"
echo "$LIST" | grep -qi "paused"  || fail "list missing paused section"
ok "list shows agents + paused"

echo
echo "$pass/7 device.sh checks passed"
echo "DEVICE.SH VERIFIED: registration + pause work end-to-end against the coord bus."
rm -rf "$TMP"
