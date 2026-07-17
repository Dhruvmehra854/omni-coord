#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  ULTIMATE OMNI — DASHBOARD deploy for Oracle Cloud Always-Free
#
#  Purpose: turn a fresh Oracle Linux 8/9 Always-Free instance into a 24/7
#  host for the OMNI control dashboard. One command:
#
#      curl -fsSL https://raw.githubusercontent.com/Dhruvmehra854/omni-coord/main/dashboard/deploy_oracle.sh | bash
#
#  What it does (no interactive prompts):
#    1. installs python3 + pip + flask + git (native dnf)
#    2. clones omni-coord into /opt/omni-coord
#    3. generates a long random OMNI_DASHBOARD_TOKEN (stored in /etc/omni/dash.env)
#    4. writes a systemd unit that runs dashboard/app.py on boot + restart
#    5. starts it and prints the cloudflared tunnel command to expose it safely
#
#  It does NOT open port 8080 to the world — you expose it through a
#  Cloudflare Tunnel (see dashboard/DEPLOY.md). The dashboard refuses to start
#  without a token, so it is never an open control panel.
# ═══════════════════════════════════════════════════════════════════════════
set -euo pipefail

COORD_DIR=/opt/omni-coord
ENV_FILE=/etc/omni/dash.env
SERVICE=/etc/systemd/system/omni-dashboard.service

echo "[omni-dash] updating system packages..."
sudo dnf -y update >/dev/null 2>&1 || sudo yum -y update >/dev/null 2>&1 || true
echo "[omni-dash] installing python3, pip, git, flask..."
sudo dnf -y install python3 python3-pip git >/dev/null 2>&1 \
  || sudo yum -y install python3 python3-pip git >/dev/null 2>&1
python3 -m pip install --quiet --upgrade pip flask || true

echo "[omni-dash] cloning omni-coord -> $COORD_DIR"
sudo mkdir -p "$(dirname "$COORD_DIR")"
if [ ! -d "$COORD_DIR/.git" ]; then
  sudo git clone -q https://github.com/Dhruvmehra854/omni-coord.git "$COORD_DIR"
fi

echo "[omni-dash] generating dashboard token..."
sudo mkdir -p /etc/omni
if [ ! -s "$ENV_FILE" ]; then
  TOKEN=$(python3 -c "import secrets;print(secrets.token_hex(24))")
  echo "OMNI_COORD=$COORD_DIR" | sudo tee "$ENV_FILE" >/dev/null
  echo "OMNI_DASHBOARD_TOKEN=$TOKEN" | sudo tee -a "$ENV_FILE" >/dev/null
fi

echo "[omni-dash] writing systemd unit -> $SERVICE"
sudo tee "$SERVICE" >/dev/null <<EOF
[Unit]
Description=ULTIMATE OMNI control dashboard
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=$ENV_FILE
WorkingDirectory=$COORD_DIR/dashboard
ExecStart=/usr/bin/python3 $COORD_DIR/dashboard/app.py
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
EOF

echo "[omni-dash] enabling + starting service..."
sudo systemctl daemon-reload
sudo systemctl enable --now omni-dashboard

sleep 3
if sudo systemctl is-active --quiet omni-dashboard; then
  echo "[omni-dash] ✅ dashboard is LIVE on http://localhost:8080"
else
  echo "[omni-dash] ⚠ service not active — check: sudo journalctl -u omni-dashboard"
fi

echo
echo "════════════════════════════════════════════════════════════════════"
echo " To expose it safely from anywhere (free), run on this box:"
echo
echo "   cloudflared tunnel --url http://localhost:8080"
echo
echo " (install cloudflared first if needed:)"
echo "   sudo dnf -y install cloudflared || \\"
echo "   curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-\$(uname -m) -o /usr/local/bin/cloudflared && sudo chmod +x /usr/local/bin/cloudflared"
echo
echo " Token is in $ENV_FILE (treat it like a password)."
echo "════════════════════════════════════════════════════════════════════"
