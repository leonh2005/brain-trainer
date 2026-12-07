#!/bin/bash
# 在 RunPod Pod 內執行（4090 / sm_89）。裝 tela + 下載 Phase 1 需要的權重（約 30 GB）。
# 用法：bash setup_pod.sh
set -euo pipefail

export TELA_MODELS="${TELA_MODELS:-/workspace/tela/models}"
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$TELA_MODELS"/{diffusion_models,text_encoders,vae,loras}

echo "=== [1/4] 系統套件 ==="
if ! command -v ffmpeg >/dev/null; then
  (apt-get update -qq && apt-get install -y -qq ffmpeg >/dev/null) 2>&1 | tail -2 || echo "ffmpeg 安裝失敗，請手動裝"
fi
command -v ffmpeg >/dev/null && echo "ffmpeg ok"

echo "=== [2/4] tela 執行檔 ==="
if ! command -v tela >/dev/null; then
  curl -L --fail -o /tmp/tela.tar.gz \
    https://github.com/sfumato-ai/tela/releases/latest/download/tela-linux-x86_64.tar.gz
  tar -xzf /tmp/tela.tar.gz -C "$HOME/.local"
  echo "installed: $(tela version 2>/dev/null | head -1 || echo '?')"
else
  echo "tela 已存在: $(tela version 2>/dev/null | head -1 || echo '?')"
fi

echo "=== [3/4] 權重（已存在會略過） ==="
pip install -q --upgrade huggingface_hub 2>&1 | tail -1 || true

dl() { # repo 遠端路徑 目標目錄
  local repo="$1" path="$2" dest="$3"
  local base
  base="$(basename "$path")"
  if [ -f "$dest/$base" ]; then echo "skip $base"; return; fi
  echo "downloading $base ..."
  if ! hf download "$repo" "$path" --local-dir /tmp/h3dl 2>/dev/null; then
    huggingface-cli download "$repo" "$path" --local-dir /tmp/h3dl
  fi
  mv "/tmp/h3dl/$path" "$dest/$base"
}

# DiT（T2V/換人都用這顆：fl2va = text/image→video + 音效）
dl sfumato-ai/MiniMax-H3-INT4 dit/minimax-h3-fl2va-int4.safetensors  "$TELA_MODELS/diffusion_models"
# 文字編碼器（4-bit，載入時自動用 text=w4a8）
dl sfumato-ai/MiniMax-H3-INT4 text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors "$TELA_MODELS/text_encoders"
# VAE（影片 int8 約 2.8G ＋ 32kHz 音效 VAE 0.6G）
dl Comfy-Org/MiniMax-H3 vae/minimax_h3_video_vae_int8_convrot.safetensors "$TELA_MODELS/vae"
dl Comfy-Org/MiniMax-H3 vae/minimax_h3_audio_vae_fp32.safetensors "$TELA_MODELS/vae"

# 換人（可選）：WITH_SWAP=1 bash setup_pod.sh  → 多 13.8 GB
if [ "${WITH_SWAP:-0}" = "1" ]; then
  echo "=== 加下換人權重 ==="
  dl sfumato-ai/MiniMax-H3-INT4 dit/minimax-h3-ref2va-int4.safetensors "$TELA_MODELS/diffusion_models"
  dl Comfy-Org/MiniMax-H3 loras/pika_h3_flex_ref2va_v1_bf16.safetensors "$TELA_MODELS/loras"
fi

echo "=== [4/4] 檢查 ==="
du -sh "$TELA_MODELS"/* 2>/dev/null
tela doctor || echo "(tela doctor 有警告，先看上面的輸出)"
echo
echo "完成。跑測試：bash $(dirname "$0")/test_t2v.sh"
