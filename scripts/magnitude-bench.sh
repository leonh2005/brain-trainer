#!/bin/bash
# 等 Magnitude 模型下載完成 → 載入 → 實測速度
# 用法：bash magnitude-bench.sh "<model id>" ["prompt"]
set -u
M=/Applications/Magnitude.app/Contents/Resources/magnitude
API=http://127.0.0.1:10100/inference/v1
ID="${1:?需要 model id}"
PROMPT="${2:-用繁體中文三句話說明什麼是 MoE 模型}"

echo "=== 等待下載完成：$ID"
for i in $(seq 1 360); do
  LINE=$("$M" models list 2>/dev/null | grep -F "$ID" | head -1)
  if echo "$LINE" | grep -qi "downloading"; then
    PCT=$(echo "$LINE" | grep -oE "Downloading [0-9]+%" | tail -1)
    [ $((i % 6)) -eq 0 ] && echo "[$(date +%H:%M:%S)] $PCT"
    sleep 20
    continue
  fi
  echo "下載狀態：$(echo "$LINE" | awk '{print $NF}')"
  break
done

echo "=== 載入模型（會吃記憶體，約 26 GB 需串流）"
time "$M" models load "$ID" 2>&1 | tail -5

echo "=== API 檢查"
curl -s --max-time 20 "$API/models" | head -c 300; echo

echo "=== 實測（第一次，含冷啟動）"
t0=$(date +%s)
OUT=$(curl -s --max-time 900 "$API/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"$ID\",\"messages\":[{\"role\":\"user\",\"content\":\"$PROMPT\"}],\"max_tokens\":200,\"stream\":false}")
t1=$(date +%s)
echo "$OUT" | /opt/homebrew/bin/python3 -c "
import sys,json
try:
  d=json.load(sys.stdin)
except Exception as e:
  print('解析失敗:', e); raise SystemExit
m=d.get('choices',[{}])[0].get('message',{})
u=d.get('usage',{})
print('回答:', (m.get('content') or '')[:300].replace(chr(10),' '))
print('tokens:', u.get('completion_tokens'), '| prompt:', u.get('prompt_tokens'))
"
echo "牆鐘時間：$((t1-t0)) 秒"

echo "=== 實測（第二次，暖機）"
t0=$(date +%s)
curl -s --max-time 900 "$API/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"$ID\",\"messages\":[{\"role\":\"user\",\"content\":\"用一句話解釋什麼是 KV cache\"}],\"max_tokens\":120,\"stream\":false}" \
  | /opt/homebrew/bin/python3 -c "
import sys,json
d=json.load(sys.stdin); u=d.get('usage',{})
print('tokens:', u.get('completion_tokens'))
"
echo "牆鐘時間：$(( $(date +%s)-t0 )) 秒"
echo "=== 記憶體"; "$M" hardware 2>/dev/null | grep -A2 "Memory" | tail -3
