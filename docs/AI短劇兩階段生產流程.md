# AI 短劇兩階段生產流程（預覽用 Colab、正式用 RunPod）

2026-12-07 建立。依據 12/6–12/7 的實測結果，把「驗證」與「量產」拆成兩個階段，避免用免費資源硬撐正式生產。

---

## 1. 為什麼要拆兩階段

同一套模型，在 T4 與 4090 上是完全不同的生產力：

| | Colab 免費 T4（Wan 2.2 GGUF） | RunPod 4090（tela + H3） |
|---|---|---|
| 一支 3 秒片段 | **255 秒** | 約 **28–35 秒** |
| VRAM | 7.1 / 15.4 GB | 11.8 GB（W4A8） |
| 解析度 | 832×480（原生 1280×704） | 736×1024 ~ 1280×704 |
| 音效 | ❌ 無 | ✅ 32kHz 立體聲 |
| 對口型 | ❌ 無 | ✅ 內建 |
| 長度 | 3 秒為上限（runtime 40 分鐘） | 20 秒以上（多窗口拼接） |
| 成本 | 免費，但額度不保證 | 約 $0.69/h |
| 一天可得 | 20–40 秒素材 | 依預算，無上限 |

**結論：T4 用來「決定要拍什麼」，4090 用來「真的拍出來」。**

---

## 2. Stage A：Colab T4 預覽（免費）

### 目的
不是為了成品，而是為了在花錢之前確定：分鏡對不對、prompt 對不對、角色像不像、風格穩不穩。

### 工具
- `~/CCProject/scripts/colab_wan/`（ComfyUI + Wan 2.2 TI2V-5B GGUF Q4）
- 官方 CLI：`~/.venvs/colab/bin/colab`

### 標準流程
```bash
colab new -s wan-t4 --gpu T4
colab exec -s wan-t4 --timeout 0 \
  --env W=832 --env H=480 --env N=49 --env PREFIX=sc01 \
  --env PROMPT="你的 prompt" \
  -f ~/CCProject/scripts/colab_wan/wan22_comfy_t4.py
colab download -s wan-t4 /content/ComfyUI/output/sc01_00001_.webm ./out/
```

### 實測數據（2026-12-07）
| 設定 | 時間 | VRAM |
|---|---|---|
| 576×320 / 25 帧 | 151 s | 9.3 GB |
| 832×480 / 49 帧 | 255 s | 7.1 GB |

- 新 session 要重下 8.5 GB（約 2–3 分鐘）；同 session 第二支起 4.3 分鐘／支
- 一個 40 分鐘 session 約可生 **7 支 3 秒鏡頭**
- 免費額度不可控（12/6 用完、12/7 早上重置）

### 出口條件（滿足才進 Stage B）
1. 分鏡與鏡頭順序定稿（每鏡一句 prompt + 一個 seed）
2. 角色參考圖定稿（正面、側面、全身），確認 Wan 產出的樣子接近角色設定
3. 風格定稿（不鎖定特定畫風：挑 3–5 張參考幀，寫出對應的 3–6 個關鍵詞；判斷標準是「看起來像」而不是「像某某年代」）
4. 至少 3 支預覽在剪輯上接得起來（動作方向、構圖、光線不打架）

---

## 3. Stage B：RunPod 4090 正式生產（付費）

### 目的
量產可剪進成片的鏡頭：高解析、帶音效、可對口型、長度夠。

### 工具
- `~/CCProject/scripts/runpod_tela/`（tela + MiniMax H3）
- 參考 `docs/RunPod_4090_AI_Movie_v2.md` 的儲存與斷路器設計

### 標準流程
1. 開 Pod：RTX 4090（Community）、PyTorch 2.x、**Network Volume 200 GB 掛 `/workspace`**、driver ≥ R570
2. `bash /workspace/setup_pod.sh` — 裝 tela + 下載 30 GB 權重（約 5–10 分鐘）
3. `bash /workspace/test_t2v.sh` — 先跑一支 3 秒確認引擎正常
4. 換人與正式鏡頭：見 `scripts/runpod_tela/README.md` 的 Ref2VA 指令
5. 跑完 **Stop**（不是 Terminate），Volume 保留、GPU 停止計費

### 成本
| 項目 | 數字 |
|---|---|
| 4090 Community | 約 $0.69/h |
| 一支 3 秒鏡頭 | 約 $0.01（DiT 28 秒） |
| 一集 60 秒（20 鏡） | 約 $3–5（含重跑） |
| Volume 200 GB | 約 $10/月（不跑也收） |

---

## 4. 兩階段之間要交接什麼

Stage A 的產出必須能直接餵進 Stage B，否則等於重做：

| 交接物 | 格式 | 為什麼重要 |
|---|---|---|
| 分鏡表 | `storyboard.json`（見 manga-ep1 既有格式） | 決定鏡號、時長、順序 |
| 每鏡 prompt | 英文六段式（H3 官方 guide 格式） | tela 需要完整提示詞 |
| **每鏡台詞 + 音檔** | `line_01.wav`（TTS 產出） | **有台詞的鏡頭靠它對嘴** |
| seed 清單 | 每鏡一個固定 seed | 重跑與微調時可控 |
| 角色參考圖 | PNG，≥1024px | Ref2VA 換人的輸入 |
| 風格參考幀 | 從 Stage A 挑 3–5 張 | 給 H3 當視覺錨點 |
| 否定詞 | 固定一組 | 避免每鏡風格漂移 |

### 台詞的生產鏈（2026-12-07 定案）
```
劇本台詞
  → TTS（本機 mlx-audio / Kokoro，免費、無 GPU）
  → 每句一個 wav（先確認語速與長度）
  → tela --audio line_01.wav（H3 對嘴，嘴巴跟著該音檔動）
  → 影片自帶台詞口型
```
- 一句 3 秒的話 ≈ 73 帧 @ 24fps；**台詞長度直接決定鏡頭帧數**，編劇時就要算
- 想改台詞重跑？只要換 wav、不換 seed，畫面構圖會保持接近
- `--audio generate` 是「讓模型自己生音效與語音」，**不能控制台詞內容**；
  要指定台詞一律用 `--audio 你的.wav`

> 注意：Wan 2.2 與 MiniMax H3 的 prompt 語法不同。Stage A 的 prompt 只能當「內容描述」，
> 進 Stage B 要改寫成 H3 的六段式（主體／動作／鏡頭／光線／風格／音效）。

---

## 5. 決策門檻：什麼時候值得升到 Stage B

| 情況 | 建議 |
|---|---|
| 只是試風格、看分鏡 | 留 Stage A |
| 需要台詞對嘴、音效 | **必須** Stage B（Wan 沒有聲音） |
| 需要 5 秒以上連續鏡頭 | Stage B（T4 的 40 分鐘 runtime 撐不住） |
| 需要 720p 以上 | Stage B |
| 一集 > 30 秒成片 | Stage B |
| 只想驗證角色一致性 | Stage A 足夠（同 seed 換場景） |

---

## 6. 風險與 fallback

| 風險 | 影響 | Fallback |
|---|---|---|
| Colab 當日額度用完 | 無法預覽 | 等隔天重置；或用 Kaggle（排隊不可控） |
| RunPod host driver < R570 | tela 起不來 | 換 host；`tela doctor` 會直接報 |
| 4090 缺貨 | 開不了 Pod | 改 A5000 / L40S（sm_89 同為預編譯支援） |
| H3 產出角色不一致 | 觀眾出戲 | 用 Ref2VA + 固定角色參考圖 + 固定 seed |
| 成本失控 | 帳單 | 設 `max_gpu_hours`；跑完一律 Stop |

---

## 7. 一句話總結

**Stage A 花時間（免費），Stage B 花錢（快）。**
先把「拍什麼」在 T4 上確認完，再用 4090 一次拍對 —— 這比在 4090 上反复試錯便宜得多。
