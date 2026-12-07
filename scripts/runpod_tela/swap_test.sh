#!/bin/bash
# 對嘴測試（不用動作參考）：角色圖 + 台詞 wav → H3 自己生成動作與嘴型
# 需先跑 setup_pod.sh WITH_SWAP=1（多下 Ref2VA DiT + Pika LoRA，約 13.8 GB）
# 用法：bash swap_test.sh
set -euo pipefail

export TELA_MODELS="${TELA_MODELS:-/workspace/tela/models}"
export PATH="$HOME/.local/bin:$PATH"
D="/workspace/swap_test"
OUT="${OUT:-/workspace/tela/out}"
mkdir -p "$OUT"

PROMPT="${PROMPT:-The girl from <Picture 1> stands by a classroom window in the late afternoon, wearing her green sailor uniform. She looks straight into the camera and speaks one short sentence, lips moving naturally with the audio. Medium close-up, slow slight push-in, soft window light, shallow depth of field, 50mm lens, film grain.}"

echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"
t0=$(date +%s)

tela render \
  --checkpoint minimax-h3-ref2va-int4.safetensors \
  --quant dit=w4a8 --quant vae-video-dec=int8 \
  --lora pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:branch \
  --ref "$D/ref_char.png:0.92mp" \
  --audio "$D/line_01.wav" \
  --size 736x1024 --frames 73 --seed 1489 \
  --prompt "$PROMPT" \
  -o "$OUT/lip_line01.mp4" \
  2>&1 | tail -40

t1=$(date +%s)
echo "=== 完成：$((t1-t0)) 秒 ==="
ls -lh "$OUT"
