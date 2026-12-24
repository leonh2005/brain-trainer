# Wan 2.2 A14B vs MiniMax H3（tela）— 一頁決策表

2026-12-07。用途：決定 RunPod 4090 上要下載哪一套權重。
適用專案：`manga-ep1`（1980s 賽璐璐動畫風短劇，有台詞、需要角色一致）。

---

## 一句話結論

**先下 H3（30 GB）。** 你要做的是「有台詞的短劇」，H3 是唯一同時有**音效 + 對口型 + 角色參考圖換人**的選項；
Wan 2.2 A14B 畫質與風格詞服從度更好，但**沒有聲音**，在短劇裡等於每個鏡頭都要另外配音對嘴。

> 2026-12-07 補充：Steven 確認「風格不鎖 1980s 賽璐璐，只要看起來像就好，但一定要有台詞」。
> 這讓 A14B 唯一的優勢（社群風格 LoRA）也失去意義 → **H3 是明確選擇**，不需要兩套並存。

### 台詞的實際做法（已確認工具支援）
tela 的 `--audio` 可以吃**外部音檔**：`--audio line_01.wav`
所以流程是：劇本台詞 → TTS 產生 wav → H3 用該 wav 對嘴。
TTS 用本機 CPU 就能跑（mlx-audio / Kokoro），不需要 GPU。

---

## 硬體與體積（實測檔案大小）

| | Wan 2.2 **A14B**（ComfyUI fp8） | **MiniMax H3**（tela INT4） |
|---|---|---|
| 主模型 | high_noise 14.29 GB + low_noise 14.29 GB = **28.6 GB** | DiT INT4 **11.8 GB** |
| 文字編碼器 | umt5 fp8 **6.7 GB** | Qwen3-VL 32B int4 **14.7 GB** |
| VAE | 1.4 GB | 影片 2.8 GB + 音效 0.6 GB |
| **合計** | **約 36.7 GB** | **約 29.9 GB** |
| 換人加購 | 無原生換人（要靠 VACE / Animate 另下 28–35 GB） | Ref2VA 11.8 GB + Pika LoRA 2.0 GB（**+13.8 GB**） |
| VRAM 需求 | 24 GB 起（fp8 + offload） | 11.8 GB（W4A8），**6 GB 可跑**（串流） |
| 4090 速度 | 未實測（推估 720p／5 秒 **4–8 分鐘**，需高＋低噪兩段取樣） | **28–35 秒／3 秒鏡頭**（官方實測，4090 W4A8） |

> 標「未實測／推估」的數字我沒有親自跑過，其餘都有出處（HF 檔案清單、tela README）。

---

## 能力對照

| 能力 | A14B | H3 | 對短劇的重要性 |
|---|---|---|---|
| 運鏡語言（推軌／環繞／跟拍） | 中上 | 中上 | 高 |
| 風格服從（`cel shading, flat colors`） | **較好** | 中 | 高 |
| 角色一致性（參考圖） | 弱（要另接 VACE/Animate） | **強（Ref2VA + Pika LoRA）** | **極高** |
| 音效生成 | ❌ | ✅ 32 kHz 立體聲 | **極高** |
| 對口型 | ❌ | ✅ 內建 | **極高** |
| 長鏡頭 | 5 秒為主，可接 | 20 秒以上（多窗口） | 中 |
| 原生解析度 | 720p | 736×1312／1280×704 | 中 |
| 4MP–16MP 靜圖 | ❌ | ✅ | 低（用不到） |
| 社群 LoRA 生態 | **豐富**（風格 LoRA 多） | 少（turbo／pika 為主） | 中 |
| 工具成熟度 | ComfyUI 原生 | tela CLI（無官方 UI） | 中 |
| 授權 | **Apache-2.0**（商用最寬鬆） | MiniMax H3 Community License：年營收 < $20M 可商用，需標註「MiniMax H3」 | 中 |

---

## 成本（RunPod 4090，$0.69/h）

| | A14B | H3 |
|---|---|---|
| 一支 3 秒鏡頭 | 推估 $0.05–0.09 | **$0.01** |
| 一集 60 秒（20 鏡，含重跑 ×2） | 推估 $2–4 | **$1.5–2** |
| 第一次下載 | 36.7 GB | 29.9 GB（+13.8 若做換人） |

---

## 建議配置

### Stage B 第一階段（現在）
只下 H3 的精簡組（29.9 GB）：

| 檔案 | 大小 |
|---|---|
| `minimax-h3-fl2va-int4.safetensors` | 11.78 GB |
| `qwen3vl_32b_minimax_h3_int4.safetensors` | 14.73 GB |
| `minimax_h3_video_vae_int8_convrot.safetensors` | 2.81 GB |
| `minimax_h3_audio_vae_fp32.safetensors` | 0.61 GB |

先驗證「文字→影片＋音效」能不能跑，再決定要不要加換人那一組（+13.8 GB）。

### 什麼時候才值得再下 A14B
只剩這兩種情況（風格需求已放寬，原本的「風格 LoRA」理由已不成立）：

1. H3 的**風格服從度不夠**，試過 prompt 仍偏寫實
2. 要做**純畫面、無台詞**的 B-roll／空鏡，不需要音效對嘴

---

## 決策樹

```
這個鏡頭有台詞／需要對嘴嗎？
├─ 有 → H3（唯一選擇，Wan 沒聲音）
└─ 沒有
   ├─ 需要特定風格 LoRA 或極致畫質 → A14B
   └─ 一般氛圍鏡頭 → H3（速度 10 倍、體積小 7 GB）
```

---

## 附註：色彩偏移（sc01_cine 的檢討）

你看到的「色調有點怪」有兩個原因，都不是模型壞掉：

1. **prompt 自己要求暖光**：`classroom window at dusk`、`warm sunset light` → 模型把整張圖往橘／綠推
2. **Wan 5B 的色彩中性度差**：低階模型容易整體偏色，且無法靠 `cel shading` 修正

修法（下次跑時用）：
- prompt 加 `neutral color balance, natural skin tones, no orange cast`
- 或把 `dusk` 改成 `late afternoon`、`warm sunset light` 改成 `soft window light`
- 後期用 ffmpeg 統一調色（`eq=saturation=0.9:gamma=1.02` + 白平衡），多鏡頭也比較容易對齊

H3 與 A14B 在色彩穩定度上都比 5B 好；這也是為什麼正式鏡頭不該在 T4／5B 上定案。
