#!/usr/bin/env bash
# 启动系统级 systemd 服务 liushuila.service
set -euo pipefail

SERVICE="liushuila.service"

if ! command -v systemctl >/dev/null 2>&1; then
  echo "未找到 systemctl，无法启动系统服务" >&2
  exit 1
fi

systemctl start "$SERVICE"
if systemctl is-active --quiet "$SERVICE"; then
  PID="$(systemctl show -p MainPID --value "$SERVICE")"
  echo "服务已启动：http://0.0.0.0:888/（$SERVICE，PID $PID）"
else
  echo "启动失败，请查看日志：journalctl -u $SERVICE -n 50 --no-pager" >&2
  exit 1
fi
