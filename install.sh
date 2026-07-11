#!/usr/bin/env bash
# ULTIMATE OMNI — one-command worker installer for a new phone/PC.
# Usage:  bash install.sh
# (On Android Termux this runs the full bootstrap; on PC it clones + configures.)
set -e
git clone git@github.com:Dhruvmehra854/omni-coord.git /tmp/omni-coord 2>/dev/null || true
bash /tmp/omni-coord/omni-worker-setup.sh
