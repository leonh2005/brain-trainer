#!/bin/bash
# Phase 1 煙霧測試：文字 → 3 秒影片 + 32kHz 立體聲音效（要在 4090 Pod 內跑）
# 用法：bash test_t2v.sh            （預設 736x1024, 73 帧 ≈ 3 秒）
#       PROMPT="..." bash test_t2v.sh
set -euo pipefail

export TELA_MODELS="${TELA_MODELS:-/workspace/tela/models}"
export PATH="$HOME/.local/bin:$PATH"
OUT="${OUT:-/workspace/tela/out}"
mkdir -p "$OUT"

PROMPT="${PROMPT:-1980s anime cel animation, a teenage girl turns toward the camera on a rooftop at dusk, wind moves her hair, warm light; soft city ambience and a single cicada. 1980s retro anime style, cel shading, flat colors, clean lineart.}"

echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"
t0=$(date +%s)

tela render \
  --checkpoint minimax-h3-fl2va-int4.safetensors \
  --quant dit=w4a8 --quant vae-video-dec=int8 \
  --spark on --spark-topk 0.15 --spark-warmup 0.12 \
  --step-cache tea --step-cache-thresh 0.30 \
  --lora none --sampler euler --cfg 1.0 --steps 25 --shift 6/3 \
  --size 736x1024 --frames 73 --audio generate --seed 2026 \
  --prompt "$PROMPT" \
  -o "$OUT/phase1_t2v.mp4" \
  2>&1 | tail -40

t1=$(date +%s)
echo "=== 完成：$((t1-t0)) 秒 ==="
ls -lh "$OUT"
