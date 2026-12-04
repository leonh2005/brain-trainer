#!/bin/bash
# 每日首次登入狀態檢查 — 只執行一次（用日期 flag 控制）
#
# 2026-10-27 修正三處：
#   1. `declare -A` 需要 bash 4+，但 macOS 內建 /bin/bash 是 3.2 → 改用一般 list
#   2. `date -v-1d` 是 BSD 語法，但 PATH 上 GNU coreutils 的 date 在前 → 明確用 /bin/date
#   3. 服務清單過時（banini-tracker/rabbit-care/timesfm/kelly-fibonacci 已退役或封存）→ 更新為現況

FLAG="/tmp/claude_daily_check_$(date +%Y-%m-%d)"
[ -f "$FLAG" ] && exit 0
touch "$FLAG"

PASS="✅" FAIL="❌" WARN="⚠️"
OUT=""

# 1. 本地 Web 服務 —— 格式：port:名稱（用一般 list 相容 bash 3.2）
SERVICES="
5070:ai-broadcast
5100:stock-analyzer
5173:dsa-vite
5250:sim-invest
5300:news-analyzer
5350:market-analysis
5380:quiz-system
5400:daytrade-replay
5455:shioaji-gateway
5460:daytrade-sim
5500:stock-screener-ai
5501:skill-tree
5600:dashboard
5650:dsa-webui
5750:last30days-web
5800:portfolio-analyzer
5810:edible-plants-api
5850:chip-tracker
5905:market-cycle-chart
5910:guru-tracker
5950:command-center
5960:pullback-buy-screener
5970:controller-media
5980:triz-solver
5990:learn-system
7799:plant-quiz
8787:thinking-proxy
8877:portfolio-monitor
8000:dsa-backend
"
OPTIONAL_SERVICES="
5050:ai-compare
"

check_port() {
  local port="$1" name="$2" level="$3"
  if lsof -nP -i :"$port" -sTCP:LISTEN 2>/dev/null | grep -q LISTEN; then
    echo "$PASS $name (port $port)"
  else
    if [ "$level" = "opt" ]; then
      echo "$WARN $name (port $port) — 停止中"
    else
      echo "$FAIL $name (port $port) — 未啟動"
    fi
  fi
}

# while 跑在 subshell，變數不會傳回 → 把結果寫進檔案再讀回
: > /tmp/.daily_check_out.$$
while IFS=: read -r port name; do
  [ -z "$port" ] && continue
  check_port "$port" "$name" "req"
done <<< "$SERVICES" > /tmp/.daily_check_out.$$ 2>/dev/null

while IFS=: read -r port name; do
  [ -z "$port" ] && continue
  check_port "$port" "$name" "opt"
done <<< "$OPTIONAL_SERVICES" >> /tmp/.daily_check_out.$$ 2>/dev/null

OUT="$(cat /tmp/.daily_check_out.$$)"$'\n'
rm -f /tmp/.daily_check_out.$$

# 2. VM 服務
VM_STATUS=$(ssh -i ~/.ssh/oracle_line_bot -o ConnectTimeout=6 -o BatchMode=yes \
  -p 4546 -o ServerAliveInterval=3 -o ServerAliveCountMax=2 ubuntu@161.33.6.190 \
  "ps aux | grep -v grep" 2>/dev/null)

if echo "$VM_STATUS" | grep -q "/telebot/"; then
  OUT+="$PASS telebot (Oracle VM)\n"
else
  OUT+="$FAIL telebot (Oracle VM) — 進程不在\n"
fi

if echo "$VM_STATUS" | grep -q "/stock-screener/"; then
  OUT+="$PASS stock-screener (Oracle VM)\n"
else
  OUT+="$FAIL stock-screener (Oracle VM) — 進程不在\n"
fi

# 3. Mac cron：voice_ideas_report 今天有沒有跑
TODAY=$(date +%Y-%m-%d)
LOG="/Users/steven/CCProject/logs/voice_ideas_report.log"
if grep -q "$TODAY" "$LOG" 2>/dev/null; then
  OUT+="$PASS voice_ideas_report (今天已執行)\n"
else
  OUT+="$WARN voice_ideas_report (今天尚未執行或無 log)\n"
fi

# 4. thread_summarizer 最後一筆日期（-v 是 BSD 語法，必須明確指定 /bin/date）
LAST=$(tail -1 /Users/steven/CCProject/logs/thread_summarizer.log 2>/dev/null | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}' | head -1)
YESTERDAY=$(/bin/date -v-1d +%Y-%m-%d)
if [ "$LAST" = "$TODAY" ] || [ "$LAST" = "$YESTERDAY" ]; then
  OUT+="$PASS thread_summarizer (最後：$LAST)\n"
else
  OUT+="$WARN thread_summarizer (最後：${LAST:-無記錄}，請確認)\n"
fi

# 5. 孤兒 headless MCP 行程（playwright-mcp等），跑超過2小時視為孤兒直接清掉
ORPHAN_COUNT=0
while read -r pid etime; do
  [ -z "$pid" ] && continue
  # etime 格式可能是 MM:SS / HH:MM:SS / DD-HH:MM:SS，超過2小時（含DD-或HH:>=2）才視為孤兒
  if echo "$etime" | grep -qE '^([0-9]+-|[2-9][0-9]*:)' ; then
    kill "$pid" 2>/dev/null && ORPHAN_COUNT=$((ORPHAN_COUNT + 1))
  fi
done < <(ps -eo pid,etime,command | grep -E 'playwright-mcp.*headless|npm exec @playwright/mcp.*headless' | grep -v grep | awk '{print $1, $2}')

if [ "$ORPHAN_COUNT" -gt 0 ]; then
  OUT+="$WARN 清掉 $ORPHAN_COUNT 個孤兒 headless MCP 行程（跑超過2小時）\n"
else
  OUT+="$PASS 無孤兒 headless MCP 行程\n"
fi

echo ""
echo "╔══════════════════════════════╗"
echo "║  每日服務狀態報告 $(date +%m/%d)       ║"
echo "╚══════════════════════════════╝"
printf '%b' "$OUT"
echo ""
