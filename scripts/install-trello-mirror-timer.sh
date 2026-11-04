#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$repo_dir" == *" "* ]]; then
  echo "Projektpfade mit Leerzeichen werden von diesem Installer nicht unterstützt." >&2
  exit 1
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Bitte als sudo-Aufruf starten: sudo $0" >&2
  exit 1
fi

service_user="${SUDO_USER:-root}"
python_bin=""
for candidate in "$repo_dir/.venv/bin/python" "$repo_dir/venv/bin/python"; do
  if [[ -x "$candidate" ]]; then
    python_bin="$candidate"
    break
  fi
done
if [[ -z "$python_bin" ]]; then
  python_bin="$(command -v python3)"
fi

cat > /etc/systemd/system/sportwerk-trello-mirror.service <<EOF
[Unit]
Description=Weekly Trello board mirror for Sportwerk
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$service_user
WorkingDirectory=$repo_dir
ExecStart=$python_bin $repo_dir/scripts/run-trello-mirror.py
EOF

cat > /etc/systemd/system/sportwerk-trello-mirror.timer <<'EOF'
[Unit]
Description=Run Sportwerk Trello board mirror every Monday at 08:00 Berlin time

[Timer]
OnCalendar=Mon *-*-* 08:00:00 Europe/Berlin
AccuracySec=1us
Unit=sportwerk-trello-mirror.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now sportwerk-trello-mirror.timer
systemctl list-timers sportwerk-trello-mirror.timer --no-pager
