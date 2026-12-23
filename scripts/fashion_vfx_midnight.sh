#!/bin/bash
# 半夜排程：關掉 Firefox 釋放記憶體 → 跑 3 段 5 秒 H3 9:16（16GB Mac 單段上限 5s）→ ffmpeg 拼接成 15 秒 → Telegram
set -u
OUT=/Users/steven/CCProject/reports/fashion_vfx
LOG=$OUT/midnight.log
APP="$HOME/Library/Application Support/Phosphene/app/current"
PY="$APP/ltx-2-mlx/env/bin/python"
CLI="$APP/agents/phosphene_cli.py"
TOKEN=$(cat /Users/steven/CCProject/.secrets/telegram_token.txt)
tg(){ curl -s -m 30 -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" --data-urlencode chat_id=7556217543 --data-urlencode "text=$1" >/dev/null; }
mkdir -p "$OUT"
exec >> "$LOG" 2>&1
echo "=== $(date) 半夜排程開始 ==="

# 1) 關 Firefox 釋放記憶體
osascript -e 'tell application "Firefox" to quit' >/dev/null 2>&1 || true
sleep 8
if pgrep -f "/Applications/Firefox.app" >/dev/null 2>&1; then
  pkill -f "/Applications/Firefox.app" 2>/dev/null || true
  sleep 6
fi
sleep 10
FREE=$(vm_stat | awk '/Pages free/{f=$3} /Pages inactive/{i=$3} END{printf "%.1f", (f+i)*16384/1073741824}')
echo "關閉 Firefox 後可用記憶體: ${FREE} GB"

# 2) 等 Phosphene 就緒
for _ in $(seq 1 60); do
  "$PY" "$CLI" servers 2>/dev/null | grep -q '^http' && break
  sleep 10
done
"$PY" "$CLI" servers 2>/dev/null | grep -q '^http' || { tg "❌ 半夜本機影片：Phosphene 未啟動"; exit 1; }

# 3) 逐段生成 5 秒（已存在就跳過）
for i in 1 2 3; do
  mkdir -p "$OUT/seg$i"
  EXIST=$(find "$OUT/seg$i" -name '*.mp4' 2>/dev/null | head -1)
  if [ -n "$EXIST" ] && [ "$(stat -f%z "$EXIST")" -gt 10000 ]; then
    echo "[seg$i] 已存在，跳過"
    continue
  fi
  tg "🎬 半夜本機影片：開始第 $i/3 段（5 秒 9:16 H3 draft）"
  JOB=$("$PY" - "$OUT" "$i" <<'PY'
import sys
sys.path.insert(0, '/Users/steven/Library/Application Support/Phosphene/app/current/agents')
from phosphene_client import Phosphene
out, i = sys.argv[1], sys.argv[2]
prompt = open(f'{out}/prompts/seg{i}.txt', encoding='utf-8').read().strip()
ph = Phosphene(url='http://127.0.0.1:8931')
r = ph.video(prompt, engine='h3', quality='draft', seconds=5,
             extra={'h3_orientation': 'portrait', 'preset_label': f'fashion_vfx_seg{i}'})
print(r['id'])
PY
)
  echo "[seg$i] 送出工作 $JOB"
  "$PY" "$CLI" wait "$JOB" --timeout 5400 --out "$OUT/seg$i"
  RC=$?
  if [ $RC -ne 0 ]; then
    ERR=$("$PY" - "$JOB" <<'PY'
import sys
sys.path.insert(0, '/Users/steven/Library/Application Support/Phosphene/app/current/agents')
from phosphene_client import Phosphene
j = Phosphene(url='http://127.0.0.1:8931').job(sys.argv[1]) or {}
print((j.get('error') or j.get('status') or 'unknown')[:400])
PY
)
    echo "[seg$i] 失敗: $ERR"
    tg "❌ 半夜本機影片：第 $i 段失敗（$ERR）"
    exit 1
  fi
  echo "[seg$i] 完成 $(date)"
done

# 4) 拼接 3 段 → 15 秒
LIST=$OUT/concat_list.txt
: > "$LIST"
for i in 1 2 3; do
  f=$(find "$OUT/seg$i" -name '*.mp4' 2>/dev/null | head -1)
  [ -z "$f" ] && { tg "❌ 半夜本機影片：找不到第 $i 段 mp4"; exit 1; }
  echo "file '$f'" >> "$LIST"
done
FINAL=$OUT/fashion_vfx_15s_9x16.mp4
if /opt/homebrew/bin/ffmpeg -y -f concat -safe 0 -i "$LIST" -c copy "$FINAL" >> "$LOG" 2>&1 && [ -s "$FINAL" ]; then
  :
else
  echo "concat -c copy 失敗，改重編碼"
  /opt/homebrew/bin/ffmpeg -y -f concat -safe 0 -i "$LIST" -c:v libx264 -crf 18 -c:a aac -b:a 192k "$FINAL" >> "$LOG" 2>&1
fi
if [ -s "$FINAL" ]; then
  DUR=$(/opt/homebrew/bin/ffprobe -v error -show_entries format=duration -of csv=p=0 "$FINAL" 2>/dev/null)
  echo "=== $(date) 完成 $FINAL duration=$DUR ==="
  tg "✅ 半夜本機 15 秒 9:16 影片完成（${DUR} 秒）：$FINAL"
  curl -s -m 180 -F chat_id=7556217543 -F caption="本機 Phosphene H3 15s 9:16 fashion VFX（3×5s 拼接）" -F document=@"$FINAL" "https://api.telegram.org/bot$TOKEN/sendDocument" >/dev/null
else
  tg "❌ 半夜本機影片：拼接失敗，log: $LOG"
  exit 1
fi
