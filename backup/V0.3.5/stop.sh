#!/usr/bin/env bash
# 停止系统级 systemd 服务 liushuila.service
set -euo pipefail

SERVICE="liushuila.service"

if systemctl is-active --quiet "$SERVICE" 2>/dev/null; then
  systemctl stop "$SERVICE"
  echo "服务已停止（$SERVICE）"
else
  echo "服务未在运行（$SERVICE）"
fi
