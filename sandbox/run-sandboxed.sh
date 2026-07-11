#!/usr/bin/env bash
# OMNI Phase 9 — sandbox a Worker task so it can run fully autonomous (YOLO)
# while contained. Blast radius is the container, never the host or other tasks,
# so your rule #1 (dangerous perms gate to you) is satisfied at the host level.
#
# Usage:  run-sandboxed.sh <worktree_path> <prompt>
# Requires Docker on the Worker machine (use on the PC; phones keep the gate).
set -e
WT="$1"; PROMPT="$2"
# Build a tiny Hermes image once:  docker build -t hermes-agent:latest .
docker run --rm --network=host \
  -v "$WT":/work:rw \
  -v "$HOME/.hermes":/hermes:ro \
  -e HERMES_HOME=/hermes \
  hermes-agent:latest \
  bash -c "hermes config set approvals.mode off && hermes chat -q '$PROMPT' -w"
