#!/bin/bash
# 每天早上 7 點掃 Obsidian Vault 的 Raw，把新文章 ingest 進 02_知識庫（Karpathy 免 RAG 筆記法）
# 由 LaunchAgent 執行（每天 07:00）
#
# 2026-12-30 起：Google Drive 的 vault 會變成 dataless（EDEADLK），所以先同步到本機複本
# ~/CCProject/vault-mirror 再讓 Claude 讀寫；跑完把有變動的檔案 push 回 Google Drive vault。

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:$PATH"

DRIVE_VAULT="/Users/steven/Library/CloudStorage/GoogleDrive-leonh2005@gmail.com/我的雲端硬碟/📚 學習 & 筆記/第二大腦"
VAULT="$HOME/CCProject/vault-mirror"
SYNC_PY="$HOME/CCProject/scripts/sync_vault_mirror.py"
TELEGRAM_TOKEN="$(cat "$HOME/CCProject/.secrets/telegram_token.txt")"
TELEGRAM_CHAT_ID="7556217543"
LOG="$HOME/CCProject/logs/obsidian_ingest.log"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG"; }

send_telegram() {
  curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_TOKEN}/sendMessage" \
    --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
    --data-urlencode "text=$1" > /dev/null 2>&1
}

# ── 1) Google Drive → 本機複本（只複製讀得到的檔；dataless 略過，不動）──────────
# INGEST_SKIP_PULL=1 可跳過（手動執行時，複本已是最新就不必等 Drive 讀取）
if [ "${INGEST_SKIP_PULL:-0}" != "1" ]; then
  /opt/homebrew/bin/python3 "$SYNC_PY" >> "$LOG" 2>&1 || true
fi

if [ ! -d "$VAULT/01_原始筆記" ]; then
  log "ERROR: 本機 vault-mirror 不存在或沒有 01_原始筆記：$VAULT"
  send_telegram "⚠️ Obsidian ingest 中止：本機 vault-mirror 不存在"
  exit 1
fi
raw_count=$(find "$VAULT/01_原始筆記" -maxdepth 1 -type f \( -iname "*.md" -o -iname "*.txt" \) | wc -l | tr -d ' ')
if [ "$raw_count" -eq 0 ]; then
  log "Raw/ 目前沒有檔案，跳過本次 ingest"
  exit 0
fi

prompt="請依照這個 vault 內 .claude/skills/knowledge-vault-ingest/SKILL.md 的流程執行今日 ingest（該檔為唯一流程依據；vault 根目錄沒有 claude.md，也沒有 Raw/ 或 Wiki/ 資料夾）。

步驟：
1. 在 vault 根目錄執行：/opt/homebrew/bin/python3 -I .claude/skills/knowledge-vault-ingest/scripts/scan_ingest_state.py
2. 依 SKILL.md 的判定與政策處理；若 verdict 為 NO_NEW_ARTICLES，就只寫「今天沒有新文章」，不碰 Index.md，也不新增或更新任何 Wiki 頁面。
3. 有新文章（raw_newer_than_last_ingest 或 threads_saved_newer_than_last_ingest 有值）就逐一讀取內容，整理進 02_知識庫（Sources 頁面，必要時 Concepts/Entities），更新 02_知識庫/Index.md，寫今天的 08_日誌。遇到 dataless / EDEADLK 就照實記在日誌，不要重試 FileProvider 調查，也不要臆測內容。

【安全規則】
- 只能讀寫這個 vault 目錄（$VAULT）底下的檔案，不要碰其他地方
- 要 ingest 的來源：01_原始筆記 與 00_收件匣/threads-saved（Steven 2026-12-30 指示：threads-saved 也要新增進 Wiki）
- 政策排除、不進 Wiki：00_收件匣/github-stars、00_收件匣/keep、03_專案/Threads 珍藏日報、05_資源/每週彙整、07_剪藏、09_Keep筆記、10_雜項
- 不改 01_原始筆記 任何檔案；不刪任何檔案
- 這是無人值守自動執行，不會有人跟你互動確認；不要呼叫 claude-mem MCP

完成後用繁體中文簡短總結（3行內）：處理了幾篇文章、新增了哪些 Wiki 頁面；如果沒有新文章要 ingest，就直接說「今天沒有新文章」。"

run_ingest() {
  local model_flag=("$@")
  (cd "$VAULT" && timeout --kill-after=10 3600 claude -p "$prompt" \
    --permission-mode acceptEdits \
    --allowedTools "Read,Write,Edit,Bash,Grep,Glob" \
    --disallowedTools "Agent,Workflow" \
    --output-format text "${model_flag[@]}" 2>>"$LOG")
}

result=$(run_ingest)
exit_code=$?

# Go 配額 429 時，改用免費模型重試一次（iceman-contributor-free 為貢獻型免費模型）
if [ "$exit_code" -ne 0 ] && printf '%s' "$result" | grep -qiE 'usage limit|429|GoUsageLimitError'; then
  log "detected Go quota limit (exit=$exit_code)，改用免費模型 iceman-contributor-free 重試一次"
  result=$(run_ingest --model iceman-contributor-free)
  exit_code=$?
fi

log "ingest 結果 (exit=$exit_code)：$result"

# ── 3) 本機複本 → Google Drive（把新增/更新的檔案寫回 vault）────────────────────
/opt/homebrew/bin/python3 "$SYNC_PY" --push >> "$LOG" 2>&1 || true

if [ "$exit_code" -eq 0 ] && [ -n "$result" ]; then
  send_telegram "🌱 Obsidian 每日 ingest 完成：
$result"
else
  send_telegram "⚠️ Obsidian ingest 執行失敗 (exit=$exit_code)，詳見 $LOG"
fi
