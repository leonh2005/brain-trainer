#!/bin/bash
# 等待 Phosphene H3 影片工作完成 → 複製到 reports/fashion_vfx → Telegram 通知
set -u
JOB="${1:-j-1a2a24db4b7-002}"
OUT=/Users/steven/CCProject/reports/fashion_vfx
LOG=$OUT/run.log
APP="$HOME/Library/Application Support/Phosphene/app/current"
PY="$APP/ltx-2-mlx/env/bin/python"
CLI="$APP/agents/phosphene_cli.py"
TOKEN=$(cat /Users/steven/CCProject/.secrets/telegram_token.txt)
tg(){ curl -s -m 30 -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" --data-urlencode chat_id=7556217543 --data-urlencode "text=$1" >/dev/null; }
mkdir -p "$OUT"
echo "=== $(date) 等待 H3 $JOB ===" >> "$LOG"
"$PY" "$CLI" wait "$JOB" --timeout 10800 --out "$OUT/video" >> "$LOG" 2>&1
RC=$?
VID=$(find "$OUT/video" -name '*.mp4' -newer "$LOG" 2>/dev/null | head -1)
[ -z "$VID" ] && VID=$(find "$OUT/video" -name '*.mp4' 2>/dev/null | head -1)
if [ -n "$VID" ]; then
  cp "$VID" "$OUT/fashion_vfx_15s_9x16.mp4"
  tg "✅ 本機 15 秒 9:16 影片完成：$OUT/fashion_vfx_15s_9x16.mp4"
  curl -s -m 180 -F chat_id=7556217543 -F caption="本機 Phosphene H3 15s 9:16 fashion VFX" -F document=@"$OUT/fashion_vfx_15s_9x16.mp4" "https://api.telegram.org/bot$TOKEN/sendDocument" >/dev/null
  echo "=== $(date) 完成 $VID (rc=$RC) ===" >> "$LOG"
else
  tg "❌ 本機影片 H3 等待結束但找不到 mp4（rc=$RC），log: $LOG"
  echo "=== $(date) 失敗 rc=$RC ===" >> "$LOG"
  tail -5 "$LOG" | tail -5
  exit 1
fi
