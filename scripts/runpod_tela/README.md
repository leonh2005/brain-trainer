# RunPod 4090 + tela（MiniMax H3 推理引擎）

2026-12-06 建立。取代「Colab T4 + ComfyUI」路線。

## 為什麼換這條路
| | Colab T4 + ComfyUI | RunPod 4090 + tela |
|---|---|---|
| tela 支援 | ❌ T4 是 sm_75，不在支援清單 | ✅ 4090 是 sm_89（預編譯 fatbin） |
| H3 權重 | 塞不下（fp16 需 24GB+） | ✅ INT4 11.8 GB，W4A8 跑得動 |
| 速度 | — | 73 帧 / 736×1024 約 20–35 秒（DiT） |
| 音效 | 無 | ✅ 32kHz 立體聲 + 對口型內建 |
| 成本 | 免費但額度用完 | 約 $0.69/h（Community 4090） |

**Phase 1（裝環境 + 下載 30GB + 跑一支測試）約 15 分鐘 ≈ $0.2。**

## 一次性準備（網頁操作，約 3 分鐘）
1. https://www.runpod.io/console/pods → **Deploy**
2. GPU：**RTX 4090**（Community Cloud 較便宜；確認 driver ≥ 570 / CUDA 12.8）
3. Template：任一 **PyTorch 2.x** 映像即可（tela 是自帶 CUDA 的執行檔，不需要裝 torch）
4. **Network Volume**：200 GB，掛在 `/workspace`（權重下次不用重載）
5. Container Disk：30 GB；Expose HTTP ports 不用開（tela 走 CLI）
6. Deploy，等 Pod 變成 Running

> ⚠️ 選 Community 前先看該 host 的 driver 版本。`tela doctor` 若報 CUDA 版本不足，換一台 host（找 driver 570 以上）。

## 在 Pod 裡執行
用 Pod 頁面的 **Web Terminal**（或 SSH）貼：

```bash
# 1) 把兩個腳本傳上去（或直接複製貼上內容）
#    最省事：在 Web Terminal 裡由上傳按鈕傳檔，或用 scp
#    也可以直接複製 setup_pod.sh / test_t2v.sh 全文貼進終端

bash /workspace/setup_pod.sh     # 裝 tela + 下載 ~30GB 權重，約 5–10 分鐘
bash /workspace/test_t2v.sh      # 3 秒 / 736x1024 / 25 步 / 帶音效
```

成品在 `/workspace/tela/out/phase1_t2v.mp4`，用 Pod 的檔案瀏覽器下載。

## 權重清單（setup_pod.sh 會自動抓）
| 用途 | repo / 檔案 | 大小 |
|---|---|---|
| DiT（文字／圖→影片＋音效） | `sfumato-ai/MiniMax-H3-INT4` · `dit/minimax-h3-fl2va-int4.safetensors` | 11.78 GB |
| 文字編碼器（4-bit） | 同上 · `text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors` | 14.73 GB |
| 影片 VAE | `Comfy-Org/MiniMax-H3` · `vae/minimax_h3_video_vae_int8_convrot.safetensors` | 2.81 GB |
| 音效 VAE（32kHz） | 同上 · `vae/minimax_h3_audio_vae_fp32.safetensors` | 0.61 GB |
| （換人加購）Ref2VA DiT | `sfumato-ai/MiniMax-H3-INT4` · `dit/minimax-h3-ref2va-int4.safetensors` | 11.77 GB |
| （換人加購）Pika LoRA | `Comfy-Org/MiniMax-H3` · `loras/pika_h3_flex_ref2va_v1_bf16.safetensors` | 1.96 GB |

## 換人（Phase 1 正式測試）
```bash
tela render \
  --checkpoint minimax-h3-ref2va-int4.safetensors --quant dit=w4a8 --quant vae-video-dec=int8 \
  --lora pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:branch \
  --ref /workspace/角色圖.png:0.92mp --ref /workspace/參考影片.mp4 --audio forced --seed 1489 \
  --prompt "Replace the person in <Video 1> with the woman from <Picture 1>, matching exact camera motion, lighting, and lip-sync." \
  -o /workspace/tela/out/swap.mp4
```

## 成本控制
- 跑完**立刻 Stop**（不是 Terminate，Stop 保留 Network Volume 且不再計 GPU 費）
- Network Volume 200GB 約 $0.014/h（$10/月），不跑也會收
- 一個 3 秒鏡頭：DiT 20–35 秒 + 載入 2 秒 ≈ **$0.01**

## 已知限制
- **只支援 N 卡**，且預編譯只有 sm_86 / sm_89 / sm_120
- 需要 driver 支援 CUDA 12.8+（R570 以上）
- 沒有官方 UI；`tela serve` 提供 HTTP API，需要圖形介面可之後再接
- 第三方「T Studio」都是 2026-12-06 當天冒出的低星專案，暫不採用

## 尚未做
- RunPod **API 自動開關機**（需 API key）。目前是網頁手動開，跑完 Stop。
  若要自動化，API 已從 `rest.runpod.io/v1` 遷到 `api.runpod.io/v2`（v1 於 2026-11-15 退役）。
