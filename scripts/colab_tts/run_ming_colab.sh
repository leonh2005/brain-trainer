#!/bin/bash
set -u
COLAB="$HOME/.venvs/colab/bin/colab"; HERE="$(cd "$(dirname "$0")" && pwd)"; S=ming-tts-t4
LOG="$HERE/run.log"; TOKEN=$(cat /Users/steven/CCProject/.secrets/telegram_token.txt)
tg(){ curl -s -m 30 -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" --data-urlencode chat_id=7556217543 --data-urlencode "text=$1" >/dev/null; }
echo "=== $(date) usage ===" > "$LOG"; "$COLAB" usage >> "$LOG" 2>&1
"$COLAB" new -s "$S" --gpu T4 >> "$LOG" 2>&1 || true
if grep -q "503\|Cannot connect\|usage limits\|Error" "$LOG"; then tg "⚠️ Colab T4 開不起來（可能今日額度用完），詳見 ~/CCProject/scripts/colab_tts/run.log"; exit 1; fi
"$COLAB" exec -s "$S" --timeout 0 -f "$HERE/ming_t4.py" >> "$LOG" 2>&1
RC=$?
if [ -f "$HERE/ming_t4.py" ] && "$COLAB" ls -s "$S" /content/Ming-3.0-tts/output/tts.wav >/dev/null 2>&1; then
  "$COLAB" download -s "$S" /content/Ming-3.0-tts/output/tts.wav "$HERE/out/ming05_tts.wav" >> "$LOG" 2>&1
  tg "✅ Ming-3.0-tts 0.5B 在 Colab T4 合成成功，音檔見下"
  curl -s -m 60 -F chat_id=7556217543 -F caption="Ming-3.0-tts 0.5B 測試：這個 feature 明天上線，我們今天先試用看看。" -F document=@"$HERE/out/ming05_tts.wav" "https://api.telegram.org/bot$TOKEN/sendDocument" >/dev/null
else
  tg "❌ Ming-3.0-tts 0.5B 在 Colab 測試失敗（rc=$RC），log 尾巴：$(tail -5 "$LOG" | tr '\n' ' ' | cut -c1-300)"
fi
"$COLAB" stop -s "$S" >/dev/null 2>&1
