#!/bin/bash
# h3.c 本機批次：SC-04 ~ SC-19（16 鏡，640×352 56 幀）
# 已驗證：512²×56幀×20步 = 20-30 分鐘，峰值 10.75GB
MODEL=/Volumes/1TOWC/h3c-model
H3=/tmp/h3c/h3
EP1=/Users/steven/CCProject/manga-ep1
OUT=$EP1/out/h3c_batch
LOG=/tmp/h3c_batch.log
mkdir -p "$OUT"

export H3_QWEN_PREFETCH=8
export H3_QWEN_PREFETCH_DEPTH=2

echo "$(date +%H:%M) 批次開始 SC-04~SC-19" > "$LOG"

for i in $(seq -w 4 19); do
  SID="SC-$i"
  if [ -s "$OUT/$SID.mp4" ]; then
    echo "$(date +%H:%M) $SID 已存在，跳過" >> "$LOG"
    continue
  fi
  PR=$(tail -1 "$EP1/prompts/shots/$SID.txt")
  IMG="$EP1/out/picks/$SID.png"
  if [ ! -f "$IMG" ]; then
    echo "$(date +%H:%M) $SID 缺首幀圖，跳過" >> "$LOG"
    continue
  fi
  echo "$(date +%H:%M) === $SID 開始 ===" >> "$LOG"
  T0=$(date +%s)
  cd /tmp/h3c || exit 1
  "$H3" -d "$MODEL" -p "$PR" \
    --first-frame "$IMG" \
    --width 640 --height 352 --frames 56 --steps 20 \
    --reuse 2 --layers 45 \
    --ssd-streaming -o "$OUT/$SID.mp4" >> "$LOG" 2>&1
  RC=$?
  T1=$(date +%s)
  echo "$(date +%H:%M) $SID 結束 rc=$RC 耗時 $(( (T1-T0)/60 )) 分 $(ls -la "$OUT/$SID.mp4" 2>/dev/null | awk '{print $5}')" >> "$LOG"
  # 第一鏡就失敗 → 環境有問題，中止避免空跑 16 次
  if [ $RC -ne 0 ] && [ ! -s "$OUT/$SID.mp4" ]; then
    echo "$(date +%H:%M) $SID 產出失敗，中止批次" >> "$LOG"
    break
  fi
done
echo "$(date +%H:%M) H3C_BATCH_DONE" >> "$LOG"
