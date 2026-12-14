#!/bin/bash
# 用 Claude Code CLI（headless）跑研究/查資料任務
#
# 用法：
#   bash cc_research.sh "幫我查 XXX，輸出 HTML 到 reports/xxx.html"
#   bash cc_research.sh "題目" -f        # -f = 前景執行（預設背景）
#
# 背景模式會把 log 寫到 /tmp/cc_research_<時間>.log 並印出路徑。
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

if [ "$MODE" = "-f" ]; then
  run 2>&1 | tee "$LOG"
else
  nohup bash -c "$(declare -f run); PROMPT=$(printf '%q' "$PROMPT"); TOOLS=$(printf '%q' "$TOOLS"); LOG=$(printf '%q' "$LOG"); run > '$LOG' 2>&1" >/dev/null 2>&1 &
  echo "背景啟動，log：$LOG"
fi
