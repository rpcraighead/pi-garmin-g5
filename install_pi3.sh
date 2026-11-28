#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Installing Raspberry Pi OS dependencies for Garmin G5..."
sudo apt-get update
sudo apt-get install -y python3-pygame python3-serial fonts-dejavu-core libdrm2 libgbm1 libgles2 libegl1 libegl-mesa0 libgl1-mesa-dri

for grp in dialout video render input; do
  if getent group "$grp" >/dev/null && ! id -nG "$USER" | grep -qw "$grp"; then
    sudo usermod -aG "$grp" "$USER"
    echo "Added $USER to $grp group."
  fi
done

echo "Installing and enabling garmin-g5.service for auto-start at boot..."
sed \
  -e "s|^User=.*|User=$USER|" \
  -e "s|^WorkingDirectory=.*|WorkingDirectory=$APP_DIR|" \
  -e "s|^ExecStart=.*|ExecStart=/usr/bin/python3 $APP_DIR/main.py --fullscreen|" \
  "$APP_DIR/garmin-g5.service" | sudo tee /etc/systemd/system/garmin-g5.service >/dev/null

sudo systemctl daemon-reload
sudo systemctl enable --now garmin-g5.service

echo ""
echo "Done! Garmin G5 is running and enabled at boot."
echo "Useful commands:"
echo "  sudo systemctl status garmin-g5.service"
echo "  journalctl -u garmin-g5.service -f"
echo "  sudo systemctl stop garmin-g5.service    # Before running --probe-serial manually"
echo "  python3 $APP_DIR/main.py --probe-serial"
