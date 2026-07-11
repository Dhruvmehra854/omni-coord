#!/data/data/com.termux/files/usr/bin/bash
# ULTIMATE OMNI — Worker bootstrap for Termux (Android). RUN ONCE.
# Installs Hermes, clones the coord/code/skills repos, taps the shared skill hub,
# and enables 24/7 autostart via Termux:Boot. After this, the phone works until
# you delete ~/.hermes/omni/stop and reboot (or run: touch ~/.hermes/omni/stop).
set -e

# ---- edit these two lines for each device ----
OMNI_GIT="git@github.com:Dhruvmehra854/omni-coord.git"
OMNI_CODE_GIT="git@github.com:Dhruvmehra854/omni-code.git"
OMNI_SKILLS_GIT="git@github.com:Dhruvmehra854/omni-skills.git"
# -----------------------------------------------

HERMES_HOME="$HOME/.hermes"
export HERMES_HOME

echo "[omni] installing Termux packages..."
pkg update -y && pkg install -y python git openssl binutils termux-api curl

echo "[omni] installing Hermes Agent..."
curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash

mkdir -p "$HERMES_HOME/omni"
git clone "$OMNI_GIT" "$HERMES_HOME/omni/coord"
git clone "$OMNI_CODE_GIT" "$HERMES_HOME/omni/code" || echo "[omni] code repo optional, clone later"
git clone "$OMNI_SKILLS_GIT" "$HERMES_HOME/skills-hub" || echo "[omni] skills hub optional"

# shared skills for every worker
hermes skills tap add "$HERMES_HOME/skills-hub" || true

# configure (interactive first time: pick provider/model, token)
hermes config set approvals.mode smart
hermes config set agent.max_turns 60

# 24/7 autostart via Termux:Boot (install that app from F-Droid separately)
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-omni.sh" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
sleep 15
nohup bash "$HOME/.hermes/omni/worker-loop.sh" >> "$HOME/.hermes/omni/worker.log" 2>&1 &
EOF
chmod +x "$HOME/.termux/boot/start-omni.sh"

echo "[omni] DONE. Install 'Termux:Boot' from F-Droid, then reboot the phone."
echo "[omni] To stop: touch ~/.hermes/omni/stop  (supervisor exits on next loop)."
echo "[omni] Tip: keep the phone on charge, Battery Optimization OFF for Termux."
