#!/bin/bash
# 重啟 cmux → OpenCode 喚醒器。必須在 cmux 的 terminal 內執行（需要 cmux socket 權限）。
# 用法：bash ~/CCProject/cmux-wake/start.sh
set -e
LOG="$HOME/.cmuxterm/logs/cmux-wake.log"
mkdir -p "$(dirname "$LOG")"
if pgrep -f "cmux-wake/wake.py" >/dev/null; then
  echo "已在執行：$(pgrep -f 'cmux-wake/wake.py' | tr '\n' ' ')"
  exit 0
fi
cd "$HOME/CCProject"
nohup /opt/homebrew/bin/python3 cmux-wake/wake.py >> "$LOG" 2>&1 &
echo "started pid $!"
