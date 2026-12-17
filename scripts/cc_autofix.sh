#!/bin/bash
# 自動修復入口：排程/腳本出錯時呼叫，讓 OpenCode agent 診斷、修復、驗證。
# 失敗（agent 回報 UNFIXED、逾時、非 0）才 Telegram 通知 Steven；成功只寫 log。
# 用法：cc_autofix.sh <source> <error_summary> [context_log_file]
set -u
export HOME=/Users/steven
export PATH="/Users/steven/.local/bin:/Users/steven/.opencode/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin"
CC=/Users/steven/CCProject
LOG="$CC/logs/cc_autofix.log"
LOCK=/tmp/cc_autofix.lock
SRC="${1:-unknown}"
ERR="${2:-}"
CTX="${3:-}"
mkdir -p "$CC/logs"
ts() { date '+%F %T'; }

# 同時只跑一個自動修復
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "[$(ts)] 跳過（另一個自動修復正在跑）：$SRC" >> "$LOG"
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# 同一來源 5 分鐘內不重複觸發
SAFE=$(echo "$SRC" | tr -c 'A-Za-z0-9_' '_')
STAMP="/tmp/cc_autofix_${SAFE}.stamp"
if [ -f "$STAMP" ] && [ $(( $(date +%s) - $(cat "$STAMP" 2>/dev/null || echo 0) )) -lt 300 ]; then
  echo "[$(ts)] 跳過（5 分鐘內已處理）：$SRC" >> "$LOG"
  exit 0
fi
date +%s > "$STAMP"

CTX_TEXT=""
if [ -n "$CTX" ] && [ -f "$CTX" ]; then
  CTX_TEXT=$(printf '\n相關日誌尾段（%s）：\n%s\n' "$CTX" "$(tail -40 "$CTX" 2>/dev/null)")
fi

PROMPT="你是 CC 的自動修復代理（無人值守）。錯誤來源：${SRC}。
錯誤摘要：
${ERR}
${CTX_TEXT}
請依序：
1. 讀相關程式碼/日誌找出根因。
2. 直接修復（可改程式碼或資料）。修改任何檔案前先備份：cp -p <檔> <檔>.bak-\$(date +%Y%m%d)；不可刪除任何檔案；不可讀寫或外傳 .secrets；改動要最小、不要順手重構。
3. 修完實際驗證（例如 curl http://127.0.0.1:5850/api/data、重跑 /Users/steven/CCProject/scripts/swing_list_sync.py）。
4. 最後一行只輸出結論：成功→ RESULT: FIXED <一句摘要>；無法安全修復→ RESULT: UNFIXED <一句原因>。
工作目錄：/Users/steven/CCProject"

OUT=$(cd "$CC" && timeout --kill-after=15 420 /Users/steven/.opencode/bin/opencode run --auto --model opencode-go/deepseek-v4.1-flash "$PROMPT" 2>&1)
code=$?
echo "[$(ts)] === 自動修復 $SRC (exit=$code) ===" >> "$LOG"
echo "$OUT" | tail -50 >> "$LOG"

if [ $code -eq 0 ] && echo "$OUT" | grep -q "RESULT: FIXED"; then
  echo "[$(ts)] $SRC 修復成功" >> "$LOG"
  exit 0
fi

# 真的修不好才通知
SUMMARY=$(echo "$OUT" | grep -E "RESULT:" | tail -1 | cut -c1-300)
if [ "${CC_AUTOFIX_NO_TG:-0}" != "1" ]; then
  TOKEN="$(cat "$CC/.secrets/telegram_token.txt")"
  curl -s -X POST "https://api.telegram.org/bot${TOKEN}/sendMessage" \
    --data-urlencode "chat_id=7556217543" \
    --data-urlencode "text=⚠️ 自動修復未成功：${SRC}
${SUMMARY:-（沒有明確結論）}
log：$LOG" > /dev/null 2>&1
fi
exit 1
