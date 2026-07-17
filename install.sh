#!/usr/bin/env bash
# ULTIMATE OMNI — universal one-command installer (Android Termux / Linux / PC).
#
# The ONLY thing you must supply are two secrets; everything else is automatic:
#   GITHUB_TOKEN  a GitHub PAT with `repo` scope (to clone + push the private army repos)
#   LLM_KEY       your LLM API key (OpenRouter / Anthropic / OpenAI / DeepSeek / ...)
#
# Paste this whole line into Termux and press enter:
#
#   GITHUB_TOKEN=*** LLM_KEY=*** OMNI_PROVIDER=custom bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/install.sh)"
#
# The command above fetches THIS file (install.sh) from the repo's default
# branch via the GitHub raw CDN. That CDN serves PUBLIC repos without auth, so
# if omni-coord is PRIVATE you must use the token-clone form below instead
# (it authenticates with your PAT and works for private repos):
#
#   GITHUB_TOKEN=*** LLM_KEY=*** bash -c "git clone https://***@github.com/Dhruvmehra854/omni-coord.git \$HOME/omni-coord && bash \$HOME/omni-coord/install.sh"
#
# (If you host the repo publicly, the raw-CDN form above also works.)
# Optional env overrides: OMNI_PROVIDER (default openrouter), OMNI_MODEL, OMNI_HEAVY=1 (PC only)
set -euo pipefail

if [ -z "${GITHUB_TOKEN:-}" ] || [ -z "${LLM_KEY:-}" ]; then
  echo "ERROR: pass GITHUB_TOKEN and LLM_KEY on the command line." >&2
  echo "Example: GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-yyy bash -c \"\$(curl -fsSL https://hermes-agent.nousresearch.com/install-omni.sh)\"" >&2
  exit 1
fi

REPO="https://github.com/Dhruvmehra854/omni-coord.git"
# Clone with a PLAIN url; Git's credential store (seeded by the user or by
# omni-worker-setup.sh) supplies the token. Avoids embedding the token in the
# URL, which prompts for a password when the env var is empty/truncated.
DEST="${OMNI_DEST:-${TMPDIR:-$HOME}/omni-coord}"
rm -rf "$DEST"
git clone "$REPO" "$DEST"
exec bash "$DEST/omni-worker-setup.sh"
