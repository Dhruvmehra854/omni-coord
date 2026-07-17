#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  ULTIMATE OMNI — ONE-COMMAND WORKER BOOTSTRAP (Termux / Android)
#
#  Paste THIS into Termux. It installs everything, clones the repos, wires
#  Hermes, taps the shared skills, enables 24/7 autostart, and STARTS the
#  worker immediately. No interactive wizard, no SSH keys to hand-copy.
#
#  The only two things a script cannot invent are secrets. Pass them as
#  environment variables on the same line:
#
#      GITHUB_TOKEN=ghp_xxx LLM_KEY=sk-or-xxx bash -c "$(curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/omni-worker-setup.sh)"
#
#  If you omit them, the script will prompt you to type them (hidden input).
#  Prefer the env-var form so the whole thing is truly hands-off.
#
#  Options (also env vars):
#      OMNI_HEAVY=1        advertise "heavy" capability (use on the PC, not phone)
#      OMNI_PROVIDER=openrouter   (openrouter | anthropic | openai | deepseek | ...)
#      OMNI_MODEL=         optional explicit model id
#      OMNI_CODE_GIT / OMNI_SKILLS_GIT / OMNI_COORD_GIT   override repo URLs
# ═══════════════════════════════════════════════════════════════════════════
set -euo pipefail
trap 'echo "[omni] ERROR on line $LINENO — setup aborted." >&2' ERR

# ---------- 1. Secrets (from env, else hidden prompt) -----------------------
prompt_secret() {  # $1=varname $2=prompt
  if [ -z "${!1:-}" ]; then
    read -rsp "$2" "$1"; echo
  fi
}
prompt_secret GITHUB_TOKEN "GitHub PAT (repo scope, hidden): "
prompt_secret LLM_KEY     "LLM API key (hidden): "
: "${OMNI_PROVIDER:=openrouter}"
# Custom (OpenAI-compatible) gateway support — e.g. the user's free gitlawb backend.
# For OMNI_PROVIDER=custom, OMNI_BASE_URL defaults to gitlawb and OMNI_MODEL to tencent/hy3,
# so the user's one-liner stays short: just add OMNI_PROVIDER=custom.
if [ "$OMNI_PROVIDER" = "custom" ]; then
  : "${OMNI_BASE_URL:=https://opengateway.gitlawb.com/v1}"
  : "${OMNI_MODEL:=tencent/hy3}"
fi
: "${OMNI_COORD_GIT:=https://github.com/Dhruvmehra854/omni-coord.git}"
: "${OMNI_CODE_GIT:=https://github.com/Dhruvmehra854/omni-code.git}"
: "${OMNI_SKILLS_GIT:=https://github.com/Dhruvmehra854/omni-skills.git}"

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
export HERMES_HOME
OMNI_DIR="$HERMES_HOME/omni"
COORD="$OMNI_DIR/coord"
CODE="$OMNI_DIR/code"
SKILLS="$HERMES_HOME/skills-hub"
echo "[omni] HERMES_HOME=$HERMES_HOME  provider=$OMNI_PROVIDER"

# ---------- 2b. Silent git auth (so runtime pushes NEVER prompt) -----------
# Cache the GitHub token in git's credential store so every clone/pull/push —
# including the worker pushing task branches at 3am — authenticates silently.
git config --global credential.helper store
printf 'https://%s@github.com\n' "$GITHUB_TOKEN" | git credential approve 2>/dev/null \
  || printf 'https://%s@github.com\n' "$GITHUB_TOKEN" >> "$HOME/.git-credentials"

# ---------- 2b. Best-effort auto-create the army repos -------------------
# If your PAT has repo-creation rights, this makes the phone command truly
# one-shot (no manual repo creation). If not, it warns and continues — the
# worker still runs against omni-coord; omni-code/skills just won't get
# pushed until you create them.
ensure_repo() {  # $1=name
  local name="$1"
  if curl -fsS -H "Authorization: Bearer $GITHUB_TOKEN" \
       "https://api.github.com/repos/Dhruvmehra854/$name" >/dev/null 2>&1; then
    echo "[omni] repo $name exists"
  else
    echo "[omni] creating private repo $name ..."
    curl -fsS -X POST -H "Authorization: Bearer $GITHUB_TOKEN" \
      -H "Content-Type: application/json" \
      -d "{\"name\":\"$name\",\"private\":true,\"auto_init\":true}" \
      "https://api.github.com/user/repos" >/dev/null 2>&1 \
      && echo "[omni]   created $name" \
      || echo "[omni]   could not auto-create $name (PAT needs repo-creation rights) — create it manually"
  fi
}
ensure_repo omni-code
ensure_repo omni-skills

# ---------- 2. Termux system packages (skipped on non-Termux) ---------------
if command -v pkg >/dev/null 2>&1 && [ -d "/data/data/com.termux" ]; then
  echo "[omni] Termux detected — installing packages..."
  pkg update -y && pkg install -y python git openssh openssl binutils termux-api curl
fi

# ---------- 3. Install Hermes Agent (non-interactive) -----------------------
if ! command -v hermes >/dev/null 2>&1; then
  echo "[omni] installing Hermes Agent..."
  curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
  # make sure the launcher is on PATH for this session
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/data/data/com.termux/files/usr/bin:$PATH"
fi
command -v hermes >/dev/null 2>&1 || { echo "[omni] FATAL: hermes not found after install." >&2; exit 1; }
echo "[omni] Hermes: $(hermes --version 2>/dev/null || echo present)"

# ---------- 4. Clone the three repos over HTTPS ---------------------------------
# We clone with a PLAIN url and let Git's credential store (seeded earlier by
# install.sh / the user) supply the token. This avoids embedding $GITHUB_TOKEN
# in the remote URL — which breaks (prompts for password) whenever the env var
# is empty, truncated on paste, or a fine-grained token is used.
mkdir -p "$OMNI_DIR"
clone_or_pull() {  # $1=url $2=dest
  local url="$1" dest="$2"
  if [ -d "$dest/.git" ]; then
    echo "[omni] $dest already present — pulling latest"
    git -C "$dest" pull -q 2>/dev/null || true
  else
    echo "[omni] cloning $url"
    # Use the credential store (XDG/global helper) — no token in URL.
    git clone "$url" "$dest"
  fi
}
clone_or_pull "$OMNI_COORD_GIT"  "$COORD"
clone_or_pull "$OMNI_CODE_GIT"   "$CODE"   || echo "[omni] code repo optional"
clone_or_pull "$OMNI_SKILLS_GIT" "$SKILLS" || echo "[omni] skills hub optional"
# keep token out of saved remotes for cleanliness
git -C "$COORD"  remote set-url origin "https://github.com/Dhruvmehra854/omni-coord.git" 2>/dev/null || true
git -C "$CODE"   remote set-url origin "https://github.com/Dhruvmehra854/omni-code.git"   2>/dev/null || true
git -C "$SKILLS" remote set-url origin "https://github.com/Dhruvmehra854/omni-skills.git" 2>/dev/null || true

# ---------- 5. Configure Hermes non-interactively ---------------------------
echo "[omni] writing Hermes config + secrets..."
hermes config set model.provider "$OMNI_PROVIDER"
if [ "$OMNI_PROVIDER" = "custom" ]; then
  hermes config set model.base_url "$OMNI_BASE_URL"
fi
[ -n "${OMNI_MODEL:-}" ] && hermes config set model.default "$OMNI_MODEL"
hermes config set agent.max_turns 60
hermes config set approvals.mode smart

# Secrets go in ~/.hermes/.env (Hermes auto-loads this). Map provider->env var.
ENV_FILE="$HERMES_HOME/.env"
touch "$ENV_FILE"
case "$OMNI_PROVIDER" in
  openrouter) KEYNAME=OPENROUTER_API_KEY ;;
  anthropic)  KEYNAME=ANTHROPIC_API_KEY ;;
  openai)     KEYNAME=OPENAI_API_KEY ;;
  deepseek)   KEYNAME=DEEPSEEK_API_KEY ;;
  custom)     KEYNAME=OPENAI_API_KEY ; hermes config set model.api_key "$LLM_KEY" ;;
  *)          KEYNAME="${OMNI_PROVIDER^^}_API_KEY" ;;
esac
grep -q "$KEYNAME=" "$ENV_FILE" 2>/dev/null || echo "$KEYNAME=$LLM_KEY" >> "$ENV_FILE"
# also stash the github token so future git ops (e.g. skills push) work
grep -q "GITHUB_TOKEN=" "$ENV_FILE" 2>/dev/null || echo "GITHUB_TOKEN=$GITHUB_TOKEN" >> "$ENV_FILE"

# ---------- 6. Tap the shared skill hub -------------------------------------
hermes skills tap add "$SKILLS" || true

# ---------- 6b. Internet learning layer (agent-reach) -----------------------
# Free, open-source internet for every worker: web/YouTube/Reddit/X/RSS/GitHub.
# Zero-config channels work out of the box; login-gated ones self-configure.
# See omni-skills/omni-internet/SKILL.md. Installed best-effort so a missing
# network/dep never blocks the worker from coming online.
if command -v pkg >/dev/null 2>&1 && [ -d "/data/data/com.termux" ]; then
  pkg install -y yt-dlp nodejs 2>/dev/null || true
fi
if command -v pip >/dev/null 2>&1 || command -v pip3 >/dev/null 2>&1; then
  pip install -q agent-reach 2>/dev/null \
    || pip3 install -q agent-reach 2>/dev/null || true
fi
# Make the manager + workers aware the internet skill is available.
hermes skills tap add "$SKILLS/omni-internet" 2>/dev/null || true
echo "[omni] internet layer (agent-reach): $(command -v agent-reach >/dev/null 2>&1 && echo present || echo 'install deferred — run: pip install agent-reach')"

# ---------- 7. Capability (light on phone, heavy on PC) ---------------------
if [ "${OMNI_HEAVY:-0}" = "1" ]; then
  touch "$OMNI_DIR/capability_heavy"
  echo "[omni] advertised HEAVY capability"
else
  echo "[omni] advertised LIGHT capability (phone)"
fi

# ---------- 8. 24/7 autostart via Termux:Boot -------------------------------
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-omni.sh" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
sleep 15
${OMNI_AGENT_NAME:+OMNI_AGENT_NAME="$OMNI_AGENT_NAME"} nohup bash "\$HERMES_HOME/omni/worker-loop.sh" >> "\$HERMES_HOME/omni/worker.log" 2>&1 &
EOF
chmod +x "$HOME/.termux/boot/start-omni.sh"

# ---------- 9. Start the worker NOW (so it's live immediately) --------------
echo "[omni] starting worker loop..."
${OMNI_AGENT_NAME:+OMNI_AGENT_NAME="$OMNI_AGENT_NAME"} nohup bash "$COORD/worker-loop.sh" >> "$OMNI_DIR/worker.log" 2>&1 &
sleep 4
if pgrep -f "worker-loop.sh" >/dev/null; then
  echo "[omni] ✅ WORKER ONLINE. It will heartbeat to the board and claim tasks."
else
  echo "[omni] ⚠ worker did not start — check $OMNI_DIR/worker.log"
fi

echo
echo "══════════════════════════════════════════════════════════════════"
echo " OMNI WORKER READY."
echo "  • Installs done, repos cloned, Hermes configured, skills tapped."
echo "  • Worker is running and will auto-restart on crash + after reboot"
echo "    (install 'Termux:Boot' from F-Droid for reboot persistence)."
echo "  • Stop anytime:  touch ~/.hermes/omni/stop"
echo "  • Logs:          tail -f ~/.hermes/omni/worker.log"
echo "══════════════════════════════════════════════════════════════════"
