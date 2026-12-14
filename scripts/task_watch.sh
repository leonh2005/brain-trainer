#!/bin/bash
# 監看背景任務：結束或逾時就輸出一行並退出。
#
# 為什麼要有這支（2026-12-14 教訓）：
#   背景任務若沒人「等它」，跑完不會有任何東西叫醒我，只能等 Steven 問「好了嗎」。
#   把它包進背景 shell 呼叫，退出即觸發 harness 通知 → 準時回報。
#
# 用法：
#   task_watch.sh <pgrep樣式> [逾時分鐘=60] [預期產出檔]
# 例：
#   task_watch.sh "cc_research" 30 ~/CCProject/reports/foo.md
#   task_watch.sh "gmaps_closed_check.py" 90
#
# 只監看不殺；逾時退出碼 2，正常結束 0。
set -u
PAT="${1:?需要 pgrep 樣式}"
TIMEOUT_MIN="${2:-60}"
EXPECT="${3:-}"
START=$(date +%s)

while LC_ALL=C pgrep -f "$PAT" >/dev/null 2>&1; do
  if [ $(( ($(date +%s) - START) / 60 )) -ge "$TIMEOUT_MIN" ]; then
    echo "[$(date +%H:%M:%S)] 逾時 ${TIMEOUT_MIN} 分鐘仍在跑：${PAT}（只監看不殺，請自行判斷）"
    exit 2
  fi
  sleep 30
done

echo "[$(date +%H:%M:%S)] 背景任務結束：${PAT}（歷時 $(( $(date +%s) - START )) 秒）"
if [ -n "$EXPECT" ]; then
  if [ -e "$EXPECT" ]; then
    echo "預期產出存在：${EXPECT}（$(wc -c < "$EXPECT" | tr -d ' ') bytes）"
  else
    echo "找不到預期產出：$EXPECT"
  fi
fi
