# Colab T4 — Wan 2.2 TI2V-5B GGUF Q4 測試

2026-12-06 建立。Colab 免費 GPU 額度當天用完（"Cannot connect to GPU backend / usage limits"），改成隔天再試。

## 檔案
| 檔案 | 用途 |
|---|---|
| `wan_colab_gguf.ipynb` | 要跑的 notebook（4 個 cell：環境→裝 ComfyUI→下載模型→跑生成並上傳結果） |
| `make_gguf_nb.py` | 產生上面 notebook 的腳本（改內容後重跑再推 gist） |
| `colab_run10.py` | Playwright 自動開 Colab、連線、按 Run all |

## 現況設定
- Gist：https://gist.github.com/leonh2005/f2f8df3ecd0174a0031681ed01827b76
- Colab URL：https://colab.research.google.com/gist/leonh2005/f2f8df3ecd0174a0031681ed01827b76/wan_colab_gguf.ipynb
- 進度／結果會 POST 到 ntfy topic：`wan22probe-steven-9f3k2`
  - 讀取：`curl -s "https://ntfy.sh/wan22probe-steven-9f3k2/json?poll=1&since=all"`
- 瀏覽器 profile：`~/.local/share/colab-profile`（Firefox，已登入 Google）

## 模型（GGUF，全部約 8.5 GB）
| 用途 | repo / 檔案 | 大小 |
|---|---|---|
| transformer | `QuantStack/Wan2.2-TI2V-5B-GGUF` / `Wan2.2-TI2V-5B-Q4_K_M.gguf` | 3.43 GB |
| text encoder | `city96/umt5-xxl-encoder-gguf` / `umt5-xxl-encoder-Q4_K_M.gguf` | 3.66 GB |
| VAE | `QuantStack/Wan2.2-TI2V-5B-GGUF` / `VAE/Wan2.2_VAE.safetensors` | 1.41 GB |

## 重跑步驟（建議：官方 CLI，比 Playwright 可靠）
```bash
bash ~/CCProject/scripts/colab_wan/run_wan_colab.sh
```
裡面做：`colab new -s wan-t4 --gpu T4` → `colab exec -s wan-t4 --timeout 0 -f wan22_comfy_t4.py`
→ `colab download` → `colab stop`。

- CLI：`~/.venvs/colab/bin/colab`（`google-colab-cli` 0.8.1，Google 官方）
- 查額度：`colab usage`（2026-12-06 實測：balance 0.00、eligible GPU 只有 T4）
- 開不了 GPU 時 `colab new` 會回 **HTTP 503**（額度或容量）
- `colab download -s <session> <遠端路徑> <本機路徑>` 抓成品

### 舊路徑（網頁自動化，備援）
```bash
/opt/homebrew/bin/python3 -u ~/CCProject/scripts/colab_wan/colab_run10.py
```
成功時 log 出現 `connect clicked` → `connected at Ns` → `run all clicked`。
若跳「Cannot connect to GPU backend / usage limits」→ 當天額度用完。

## 2026-12-07 實測結果（Colab T4 跑成功）
| 設定 | 生成時間 | VRAM 峰值 | 產出 |
|---|---|---|---|
| 576×320、25 帧（1.56 秒） | 151 秒 | 9,261 MiB | `out/wan22_t4_00001_.webm` 222 KB |
| **832×480、49 帧（3.06 秒）** | **255 秒** | 7,149 MiB | `out/wan22_480p_00001_.webm` 319 KB |
| **1280×704、49 帧、30 步（3.06 秒）** | **856 秒（14.3 分）** | 未量到峰值（跑完已釋放） | `out/sc01_cine_00001_.webm` 365 KB |

### 1280×704 + 完整攝影 prompt 的差異（2026-12-07 對照）
同一顆模型，只改 prompt 與參數，結果：
- ✅ 推軌（dolly in）**有作用**：frame 0 → 48 主體明顯放大
- ✅ 轉頭、說話（嘴巴張合）**有作用**，嘴部不再破裂
- ✅ 景深／前後景有做出來（前景窗框、背景教室課桌）
- ❌ 風格漂移：`cel shading, flat colors` 沒完全遵守，成品偏現代動畫／厚塗
- ❌ 光線過硬：半張臉掉進全黑陰影
- ❌ 前景元素會擋臉（frame 48 左側 1/3 被柱子遮住）
- ❌ 仍無音效

**結論：prompt 能修好「運鏡／構圖／景深／嘴」，修不了「風格穩定度」與「光影控制」—— 那是 5B + Q4 的上限。**

- 額度：早上 10:00 已重置，`colab new -s wan-t4 --gpu T4` 直接 READY
- 每支新 session 要重下 8.5 GB（session 停止後 /content 會清空）→ 約 2–3 分鐘
- 同一 session 內第二支起只要 4–4.5 分鐘／支
- 畫質：832×480 已可當分鏡預覽；抽格 24 與 45 比對，角色一致、無閃爍碎裂

### 踩到的兩個坑（已修進 `wan22_comfy_t4.py`）
1. **VAE 檔名**：`hf_hub_download` 會保留 repo 子目錄 → ComfyUI 只認得 `VAE/Wan2.2_VAE.safetensors`，
   送出時報 `value_not_in_list`。修法：下載後搬到 `models/vae/wan2.2_vae.safetensors`，
   並從 `/object_info` 動態挑檔名。
2. **protobuf 版本**：Colab 內建 6.33.6，sentencepiece 的 gencode 是 7.36.1 →
   `CLIPLoaderGGUF` 載入 umt5 時 `VersionError`。修法：`pip install -U "protobuf>=7.36.1"`。

### 參數化（2026-12-07 加）
```bash
colab exec -s wan-t4 --timeout 0 \
  --env W=832 --env H=480 --env N=49 --env PREFIX=wan22_480p \
  -f wan22_comfy_t4.py
```
可用 `W` / `H` / `N` / `STEPS` / `PROMPT` / `PREFIX`。`N` 必須是 4n+1。

### 踩到的兩個坑（已修進 `wan22_comfy_t4.py`）
1. **VAE 檔名**：`hf_hub_download` 會保留 repo 子目錄 → ComfyUI 只認得 `VAE/Wan2.2_VAE.safetensors`，
   送出時報 `value_not_in_list`。修法：下載後搬到 `models/vae/wan2.2_vae.safetensors`，
   並從 `/object_info` 動態挑檔名。
2. **protobuf 版本**：Colab 內建 6.33.6，sentencepiece 的 gencode 是 7.36.1 →
   `CLIPLoaderGGUF` 載入 umt5 時 `VersionError`。修法：`pip install -U "protobuf>=7.36.1"`。

## 已知事實（2026-12-06 實測）
- Colab 免費 runtime：T4，VRAM 15 GB，系統 RAM **13.6 GB**，runtime 上限約 40 分鐘（compute units = 0）- `Wan-AI/Wan2.2-TI2V-5B` 是原版格式，**沒有 model_index.json**，diffusers 載入會 404
- diffusers 格式是 `Wan-AI/Wan2.2-TI2V-5B-Diffusers`，但權重 fp32 共 **34.2 GB**，T4 的 RAM/VRAM 都放不下 → 才改用 GGUF Q4 + ComfyUI
- ComfyUI 官方範例 workflow：`comfyanonymous/ComfyUI_examples/wan22/text_to_video_wan22_5B.json`
  （節點：UNETLoader→ModelSamplingSD3(shift 8)→KSampler(uni_pc, cfg 5)→VAEDecode→SaveWEBM；latent 用 `Wan22ImageToVideoLatent`）
- 測試參數：576×320、25 帧、20 steps，約 3–10 分鐘（T4 預估）

## 不要在這台（Colab T4）上試 tela
`sfumato-ai/tela`（MiniMax H3 的 C++/CUDA 推理引擎）預編譯檔只有 **sm_86（3060/3090）、sm_89（4090）、sm_120（Blackwell）**，
T4 是 **sm_75**，不在支援清單；原始碼編譯需 CUDA 12.8+，核心用 FP8/SageAttention 等 Turing 沒有的指令。
要用 tela 就是 RunPod 4090（sm_89）或自備 12 GB 以上的 N 卡。
