#!/bin/bash
# 用 Claude Code CLI（headless）跑研究/查資料任務
#
# 用法：
#   bash cc_research.sh "幫我查 XXX，輸出 HTML 到 reports/xxx.html"     # 前景（預設）
#   bash cc_research.sh "題目" -b                                     # 脫離終端背景（需自己看 log）
#
# 預設前景是刻意的：本腳本幾乎都由「背景 shell」呼叫，
# 若腳本自己再去背景化，外層 shell 會秒退，完成通知就會提早觸發（2026-12-14 踩過）。
# 要真正脫離請用 -b，並自行追蹤 /tmp/cc_research_<時間>.log。
set -u
PROMPT="${1:?需要任務描述}"
MODE="${2:-}"

TOOLS="WebSearch,WebFetch,Read,Write,Edit,Glob,Grep"
LOG="/tmp/cc_research_$(date +%H%M%S).log"

run() {
  cd /Users/steven/CCProject || exit 1
  claude -p "$PROMPT" \
    --allowedTools "$TOOLS" \
    --add-dir /Users/steven/CCProject \
    --output-format text
}

if [ "$MODE" = "-b" ]; then
  nohup bash -c "$(declare -f run); PROMPT=$(printf '%q' "$PROMPT"); TOOLS=$(printf '%q' "$TOOLS"); LOG=$(printf '%q' "$LOG"); run > '$LOG' 2>&1" >/dev/null 2>&1 &
  echo "已脫離終端背景執行，log：$LOG"
else
  echo "log：$LOG"
  run 2>&1 | tee "$LOG"
fi
