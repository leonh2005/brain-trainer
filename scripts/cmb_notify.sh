#!/bin/bash
# ============================================================
# CMB 按心 — 結束通知
# 等 CMB 迴圈程序結束後，把 log 最後一行推播到 Telegram
# 用法: cmb_notify.sh <pid> <logfile>
# ============================================================
PID="$1"
LOGF="$2"
TOKEN_FILE="$HOME/CCProject/.secrets/telegram_token.txt"

[ -z "$PID" ] && exit 0

while ps -p "$PID" -o comm= 2>/dev/null | grep -qE '(^|/)adb$'; do sleep 5; done
sleep 1

RESULT=$(tail -1 "$LOGF" 2>/dev/null)
[ -z "$RESULT" ] && RESULT="(無輸出)"
TOKEN=$(cat "$TOKEN_FILE" 2>/dev/null)
if [ -n "$TOKEN" ]; then
  curl -s -m 10 "https://api.telegram.org/bot$TOKEN/sendMessage" \
    -d chat_id=7556217543 --data-urlencode "text=🤖 CMB 按心結束：$RESULT" >/dev/null 2>&1
fi

# 清掉本次 PID 檔（仍指向自己才刪），避免殘留造成下次啟動誤擋
PIDF="$HOME/.cmb_like.pid"
[ "$(cat "$PIDF" 2>/dev/null)" = "$PID" ] && rm -f "$PIDF"
