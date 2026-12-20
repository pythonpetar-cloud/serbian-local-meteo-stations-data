#!/usr/bin/env bash
# Update the bot on the Oracle Cloud VM: pull the latest code from GitHub
# into the existing clone and restart the meteo-bot service.
#
# Push your commits first; the VM deploys what is on origin/main.
#
# Usage:
#   ./deploy/deploy.sh
#
# Optional:
#   VM_HOST  default: 152.70.46.131
#   VM_USER  default: ubuntu
#   SSH_KEY  default: ~/.ssh/oracle_vm_key
set -euo pipefail

VM_HOST="${VM_HOST:-152.70.46.131}"
VM_USER="${VM_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/oracle_vm_key}"
APP_DIR="/home/$VM_USER/serbian-local-meteo-stations-data"
SERVICE="meteo-bot"

if [ -n "$(git status --porcelain --untracked-files=no)" ] || \
   [ "$(git rev-parse HEAD)" != "$(git rev-parse '@{u}' 2>/dev/null)" ]; then
  echo "Warning: local main has uncommitted or unpushed changes; the VM gets origin/main only." >&2
fi

ssh -i "$SSH_KEY" -o IdentitiesOnly=yes "$VM_USER@$VM_HOST" \
  "APP_DIR='$APP_DIR' SERVICE='$SERVICE' bash -s" <<'REMOTE'
set -euo pipefail
cd "$APP_DIR"

echo "==> Pulling latest code"
git pull --ff-only
git log --oneline -1

echo "==> Installing requirements"
venv/bin/python -m pip install -q -r requirements.txt

echo "==> Restarting $SERVICE"
sudo systemctl restart "$SERVICE"
sleep 5
sudo systemctl --no-pager --lines=10 status "$SERVICE" || true
systemctl is-active --quiet "$SERVICE"
REMOTE

echo "==> Done. Logs: ssh -i $SSH_KEY $VM_USER@$VM_HOST 'journalctl -u $SERVICE -f'"
