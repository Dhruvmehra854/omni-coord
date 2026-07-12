#!/usr/bin/env bash
# ULTIMATE OMNI — universal one-command installer (Android Termux / Linux / PC).
#
# The ONLY thing you must supply are two secrets; everything else is automatic:
#   GITHUB_TOKEN  a GitHub PAT with `repo` scope (to clone + push the private army repos)
#   LLM_KEY       your LLM API key (OpenRouter / Anthropic / OpenAI / DeepSeek / ...)
#
# Paste this whole line into Termux and press enter:
#
#   GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-yyy bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/omni-worker-setup.sh)"
#
# If you host this repo publicly, you can instead fetch the script directly:
#   GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-yyy bash -c "git clone https://$GITHUB_TOKEN@github.com/Dhruvmehra854/omni-coord.git /tmp/omni-coord && bash /tmp/omni-coord/omni-worker-setup.sh"
#
# Optional env overrides: OMNI_PROVIDER (default openrouter), OMNI_MODEL, OMNI_HEAVY=1 (PC only)
set -euo pipefail

if [ -z "${GITHUB_TOKEN:-}" ] || [ -z "${LLM_KEY:-}" ]; then
  echo "ERROR: pass GITHUB_TOKEN and LLM_KEY on the command line." >&2
  echo "Example: GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-yyy bash -c \"\$(curl -fsSL https://hermes-agent.nousresearch.com/install-omni.sh)\"" >&2
  exit 1
fi

REPO="https://${GITHUB_TOKEN}@github.com/Dhruvmehra854/omni-coord.git"
DEST="/tmp/omni-coord"
rm -rf "$DEST"
git clone "$REPO" "$DEST"
exec bash "$DEST/omni-worker-setup.sh"
