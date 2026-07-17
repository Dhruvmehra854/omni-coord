#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  ULTIMATE OMNI — device.sh  (Manager-side fleet enrollment helper)
#
#  Registers / deregisters OMNI worker devices on the coord bus WITHOUT
#  having to remember the one-line installer, and WITHOUT touching the shared
#  task board or any other agent's heartbeat file.
#
#      scripts/device.sh add <name> <light|heavy>
#          → prints the EXACT install one-liner for that device class
#          → registers  agents/<name>.json  in state "provisioning"
#            (the worker flips it to idle/working once it actually boots)
#
#      scripts/device.sh remove <name>
#          → marks the agent paused via  control/paused.json
#            (the worker sees this and idles out; safe, no kill needed)
#
#      scripts/device.sh list
#          → shows registered agents + paused state
#
#  WHAT IT WRITES (and ONLY this — every other coord file is left alone):
#    • agents/<name>.json  — same shape heartbeat.py writes:
#        {"state":"provisioning","ts":<epoch>,"capability":"light|heavy"}
#    • control/paused.json — same shape worker.py reads:
#        {"paused":["name", ...]}
#
#  IDENTITY NOTE: <name> is a LABEL you choose for the device. The worker's
#  real id is generated at boot from `hostname-<rand>` (see worker-loop.sh) and
#  written to ~/.hermes/omni/agent_id, so the live heartbeat file is
#  agents/<hostname>-<rand>.json. The provisioning record is the pre-registration
#  the dashboard shows immediately; the device flips to live under its generated
#  id. The dashboard joins devices by capability + state, not by exact filename,
#  so the two stay coherent.
#
#  Env overrides (optional):
#    OMNI_COORD   path to the omni-coord clone (default: repo root of this script)
#    OMNI_REPO    github repo slug for the installer URL (default Dhruvmehra854/omni-coord)
#    OMNI_BRANCH  installer branch (default: main)
#
#  Portable by design: writes JSON with printf (no python/jq dependency, so it
#  runs on Termux, Linux, macOS, and even a Windows dev box unchanged).
#  Secrets are NEVER printed by this script — you paste them on the device.
# ═══════════════════════════════════════════════════════════════════════════
set -euo pipefail

# ---- resolve the coord repo root -----------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export OMNI_COORD="${OMNI_COORD:-$(cd "$SCRIPT_DIR/.." && pwd)}"

AGENTS_DIR="$OMNI_COORD/agents"
CONTROL_DIR="$OMNI_COORD/control"
PAUSED_FILE="$CONTROL_DIR/paused.json"
REPO="${OMNI_REPO:-Dhruvmehra854/omni-coord}"
BRANCH="${OMNI_BRANCH:-main}"
INSTALL_URL="https://raw.githubusercontent.com/${REPO}/${BRANCH}/install.sh"

# ---- helpers --------------------------------------------------------------
log() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

ensure_dirs() { mkdir -p "$AGENTS_DIR" "$CONTROL_DIR"; }

# Atomic write helper: $1 = target path, stdin = content (tmp sibling + rename).
_atomic() {
  local target="$1" tmp
  tmp="$(mktemp "${target}.XXXXXX")"
  cat >"$tmp"
  mv "$tmp" "$target"
}

register_agent() {  # $1=name $2=capability
  local name="$1" cap="$2" ts
  ts="$(date +%s)"
  ensure_dirs
  _atomic "$AGENTS_DIR/${name}.json" <<JSON
{
  "state": "provisioning",
  "ts": ${ts},
  "capability": "${cap}"
}
JSON
  log "  registered agents/${name}.json (state=provisioning, capability=${cap})"
}

mark_paused() {  # $1=name
  local name="$1" ids id first
  ensure_dirs
  local existing=""
  if [ -f "$PAUSED_FILE" ]; then
    # flatten newlines so the array regex matches reliably, then pull ids
    existing="$(tr -d '\n' < "$PAUSED_FILE" 2>/dev/null \
               | grep -oE '"paused"[[:space:]]*:[[:space:]]*\[[^]]*\]' \
               | sed -E 's/.*\[//; s/\].*//' \
               | grep -oE '"[^"]+"' | tr -d '"' | tr '\n' ' ')" || existing=""
  fi
  # dedupe + sort so the file is stable across runs
  ids="$(
    { printf '%s\n' "$existing" "$name"; } \
      | tr ' ' '\n' | grep -v '^$' | sort -u | tr '\n' ' '
  )"
  # Build the whole file in one atomic tmp+rename.
  {
    printf '{\n  "paused": ['
    first=1
    for id in $ids; do
      [ "$first" = 1 ] && first=0 || printf ', '
      printf '"%s"' "$id"
    done
    printf ']\n}\n'
  } >"$PAUSED_FILE.tmp"
  mv "$PAUSED_FILE.tmp" "$PAUSED_FILE"
  log "  marked ${name} paused -> [$(echo $ids | sed 's/ /, /g')]"
}

print_install_oneliner() {  # $1=name $2=capability
  local name="$1" cap="$2"
  local heavy_flag=""
  [ "$cap" = "heavy" ] && heavy_flag="OMNI_HEAVY=1 "
  log "  install one-liner for ${name} (${cap}):"
  log "    GITHUB_TOKEN=<your-PAT> LLM_KEY=<your-LLM-key> ${heavy_flag}\\"
  log "      bash -c \"\$(curl -fsSL ${INSTALL_URL})\""
  log "  (paste that entire block into Termux on the phone / a shell on the PC)"
}

cmd_list() {
  ensure_dirs
  log "Registered agents:"
  if [ -d "$AGENTS_DIR" ]; then
    local f n st cap
    for f in "$AGENTS_DIR"/*.json; do
      [ -e "$f" ] || continue
      n="$(basename "$f" .json)"
      st="$(grep -oE '"state"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*"$' | tr -d '"')"
      cap="$(grep -oE '"capability"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*"$' | tr -d '"')"
      log "  - ${n}  state=${st:-?}  capability=${cap:-?}"
    done
  fi
  log "Paused:"
  if [ -f "$PAUSED_FILE" ]; then
    # flatten newlines, then capture only the quoted ids inside the paused array
    tr -d '\n' < "$PAUSED_FILE" 2>/dev/null \
      | grep -oE '"paused"[[:space:]]*:[[:space:]]*\[[^]]*\]' \
      | sed -E 's/.*\[//; s/\].*//' \
      | grep -oE '"[^"]+"' | tr -d '"' | sed 's/^/  - /'
  else
    log "  (none)"
  fi
}

# ---- dispatch -------------------------------------------------------------
case "${1:-}" in
  add)
    [ $# -eq 3 ] || die "usage: device.sh add <name> <light|heavy>"
    name="$2"; cap="$3"
    case "$cap" in light|heavy) ;; *) die "capability must be 'light' or 'heavy' (got '$cap')" ;; esac
    [ -n "$name" ] || die "agent name required"
    case "$name" in */*|*" "*) die "agent name must be a single token (no spaces or slashes)" ;; esac
    print_install_oneliner "$name" "$cap"
    register_agent "$name" "$cap"
    log "done. When the device first boots it will flip state -> idle and start heartbeating."
    ;;
  remove)
    [ $# -eq 2 ] || die "usage: device.sh remove <name>"
    name="$2"
    [ -n "$name" ] || die "agent name required"
    mark_paused "$name"
    log "done. ${name} is now paused (no new tasks dispatched). Resume from the dashboard."
    ;;
  list)
    cmd_list
    ;;
  ""|-h|--help|help)
    log "ULTIMATE OMNI device.sh"
    log "  bash scripts/device.sh add <name> <light|heavy>   # print installer + register"
    log "  bash scripts/device.sh remove <name>              # pause the device"
    log "  bash scripts/device.sh list                       # show agents + paused"
    log "Env: OMNI_COORD (repo path), OMNI_REPO (slug), OMNI_BRANCH"
    ;;
  *)
    die "unknown command '$1' (try: add | remove | list)"
    ;;
esac
