#!/bin/bash
# 每 5 分鐘檢查 Tailscale 是否被關掉（"Tailscale is stopped"），是的話自動開回來。
# 2026-12-15、12-17 兩次「AI 指揮中心連不上」都是 Tailscale App 被關 → 所有 MagicDNS / 100.x 網址失效。
set -u
T="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
LOG="$HOME/CCProject/logs/tailscale_keepalive.log"
status=$("$T" status 2>&1)
if echo "$status" | grep -q "Tailscale is stopped"; then
  echo "$(date '+%F %T') Tailscale stopped → 重新開啟" >> "$LOG"
  open -a Tailscale
  sleep 4
  "$T" up >> "$LOG" 2>&1
  sleep 2
  if "$T" status 2>&1 | grep -q "stevenmac-mini"; then
    echo "$(date '+%F %T') 已恢復" >> "$LOG"
  else
    echo "$(date '+%F %T') 重開後仍未上線" >> "$LOG"
  fi
fi
exit 0
