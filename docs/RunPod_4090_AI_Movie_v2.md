# RunPod 4090 ＋ ComfyUI AI 電影製作系統（v2 修訂版）

> 修訂原則：**先量一個鏡頭，再規模化**。所有數字都要用 Phase 1 的實測回填，不得用估算當保證。
> 主要變更：儲存 100→200GB、生成 576p→upscale 720p、FLUX Dev→Schnell（商用）、角色一致性方法具體化、口型改 LatentSync、幀率改原生 25fps 交付、新增硬性成本斷路器與自動 QC。

---

## 1. 目標與現實邊界

| 項目 | v1 假設 | v2 現實邊界 |
|---|---|---|
| 輸出 | 720p 30fps | **生成 576×1024 或 576p → 2× upscale 到 720p**；交付 **25fps**（要 30fps 另做時間重採樣） |
| 影片模型 | LTX-2.3 FP8 直出 720p | LTX-2.3 **6-bit/FP8 + offload**，576p 起；720p 直出留給 32GB 以上 |
| 儲存 | 100GB Network Volume | **200GB volume ＋ 本機 NVMe 放熱模型** |
| 單部 GPU 時數 | 20–30h | **16–25h（含 2–3h 垂直切片）**，以實測回填 |
| 商用 | 未檢查 | Phase 0 必須逐模型確認授權；**FLUX 用 Schnell（Apache）** |

**硬性停損**：Phase 1 若「單鏡 > 6 分鐘」或「VRAM 峰值 > 23GB」，停止規模化，改方案（見 §13）。

---

## 2. 架構

```text
Mac mini（控制端，OpenCode 執行處）
├── Dashboard（Streamlit，跑在 Mac，不佔 GPU）
├── SQLite（專案/鏡頭/成本）
├── SSH tunnel → Pod:8188（ComfyUI API 只綁 127.0.0.1）
└── 備份目的地（外接碟 + S3/B2）

RunPod Pod（RTX 4090 24GB）
├── /workspace（Network Volume 200GB）：專案、資料庫、冷模型、輸出
├── /models-hot（Container/local NVMe）：LTX、FLUX、Wan 熱模型
└── ComfyUI + queue worker
```

- **OpenCode 只在 Mac 執行**，透過 SSH 在 Pod 上跑 idempotent 腳本；不在 Pod 內開互動 session。
- ComfyUI 不直連公網；只用 SSH tunnel。Dashboard 若有對外，必須加 BasicAuth。

---

## 3. 儲存策略（修正 v1 的致命點）

| 位置 | 內容 | 原因 |
|---|---|---|
| Network Volume 200GB | 專案、SQLite、workflow JSON、冷模型、備份 | 持久化 |
| Container/local NVMe 100GB | LTX-2.3、FLUX、Wan 5B 熱模型 | 網路磁碟讀取慢，換模型會拖垮節奏 |
| Mac 外接碟 | 最終影片、picked 素材、DB dump | 交付與備份 |

- 模型下載到 volume 後，**rsync 到 local NVMe** 再載入。
- Pod 重啟（換 host）會清空 container disk → 啟動腳本要自動重新同步熱模型。
- **不要**把 model 放 container 當唯一副本。

---

## 4. Phase 0：稽核與授權（0.5h，唯讀）

1. GPU/VRAM/驅動/CUDA/PyTorch/Python。
2. volume 掛載與實際容量（`df -h`）。
3. 熱模型碟可用空間 ≥ 60GB。
4. 逐一確認模型存在性與**商用授權**：
   - LTX-2.3（授權條款）
   - FLUX.1 **Schnell**（Apache-2.0，可商用）
   - Wan 2.2（Apache-2.0）
   - CosyVoice 3／ACE-Step／LatentSync（各自授權）
5. 確認 ComfyUI 版本與 custom node commit，寫入 `reports/model_inventory.json`。

**Gate 0**：任何模型查不到官方來源或授權不明 → 不進 Phase 1。

---

## 5. Phase 1：垂直切片（2–3h，只做 1 個鏡頭）

選一個「有對白的中景」，完整走完：

```
FLUX Schnell 出角色母圖（含 3 角度參考）
→ LTX-2.3 I2V 5 秒（576p）
→ CosyVoice 3 產對白（16-bit 48kHz）
→ WhisperX 強制對齊 → LatentSync 口型
→ ACE-Step 配樂 + ControlFoley 音效
→ RIFE 補到 50fps → 5008 或 ESRGAN 2× → 720p
→ FFmpeg 合成（25fps 交付）→ 人工檢視
```

**必須量測並寫入 `reports/phase1_metrics.json`**：

| 指標 | 用途 |
|---|---|
| 單鏡 GPU 秒數（各階段分開） | 回推整部成本 |
| VRAM 峰值（`nvidia-smi --query-gpu`） | 決定候選數與解析度 |
| 口型偏移（ms） | 決定是否需要換 lip sync 模型 |
| 畫面相似度（InsightFace vs 母圖） | 決定一致性方法 |
| 失敗/重試次數 | 校準抽卡率 |

**Gate 1**：單鏡總時間 ≤ 6 分鐘、VRAM ≤ 23GB、口型偏移 ≤ 80ms 才進入 Phase 2。

---

## 6. Phase 2：角色一致性與 10 鏡批次（6–10h）

### 一致性方案（二選一，依 Phase 1 結果）

| 方案 | 適用 | 成本 |
|---|---|---|
| **PuLID / IPAdapter（免訓練）** | 角色少、外觀固定 | 0 訓練時間，彈性低 |
| **每角色 LoRA 訓練**（15–30 張、1500–2000 steps） | 60 鏡長期使用、要求高 | 每角色 30–60 分鐘 GPU |

- 每張生成圖自動跑 **InsightFace cosine 相似度**；< 0.6 自動標 `rejected`，不進人工審。
- 服裝/場景用 FLUX 參考圖 + ControlNet（depth/lineart）鎖定。

### 批次與審核

- Shot Queue 狀態機照 v1，但新增：
  - `auto_rejected`（QC 未過，不佔人工時間）
  - `needs_human`（相似度/口型邊界值）
- 每鏡最多 3 候選，**平均目標 2.0**（靠 QC 自動淘汰）。
- 每次 attempt 存 seed、workflow hash、模型 hash、Git commit。

---

## 7. Phase 3：全片生產（12–20h）

- 60 鏡依 Phase 1 實測單價排程，**夜間連續跑**。
- 每 10 鏡自動 checkpoint：DB dump + 已批准片段 rsync 回 Mac。
- Pod 中斷後：啟動時用 `/history` 對帳，把 `generating` 的 shot 轉 `retry`，不重跑已 approved。

---

## 8. 音訊與後製規格（補 v1 缺漏）

| 項目 | 規格 |
|---|---|
| 對白 | -18 ~ -16 LUFS，48kHz，單聲道轉立體 |
| 音樂 | -20 LUFS，對白段落 ducking -12dB |
| 音效 | -20 ~ -18 LUFS，依畫面同步 |
| 整體輸出 | **-16 LUFS**、True Peak -1dBTP |
| 口型 | LatentSync；WhisperX 對齊；偏移 > 80ms 視為失敗 |
| 幀率 | **原生 25fps 交付**；若必須 30fps，用 `fps=30` 搭配 `-vsync cfr`，音訊以毫秒時間戳重對，不可先補 50 再降 |
| 容器 | MP4 / H.264（交付）、ProRes（母帶，可選） |

---

## 9. 自動 QC（v1 沒有，這是省時間的關鍵）

每個候選自動檢查，不合格直接 `auto_rejected`：

1. 臉部相似度（InsightFace）
2. 黑幀／凍結幀（ffmpeg `blackdetect`、`freezedetect`）
3. 畫面品質（CLIP-IQA / MUSIQ 分數）
4. 音訊靜音、爆音、削波
5. 口型偏移（用對齊時間戳比對）
6. 解析度／幀率／時長是否符合 shot spec

目標：**自動淘汰 60–70% 候選**，人工只看通過的。

---

## 10. 成本模型與斷路器（修正 v1）

### 單部片估算（以 Phase 1 實測回填）

| 階段 | 假設 | GPU 小時 |
|---|---|---|
| 垂直切片 | 1 鏡全流程 | 2–3 |
| 影片生成 | 60 鏡 × 平均 2 候選 × 2.5–4 分 | 5–8 |
| 重試緩衝 | +30% | +2–3 |
| 口型 | 60 × 1.5 分 | 1.5 |
| 音訊/補幀/upscale | 批次 | 1–2 |
| 合計 | | **12–18h** |
| 含除錯與人工等待 | | **16–25h** |

- 單價以建立 Pod 時實際報價為準（v1 的 $0.89/h 僅為上限估算）。
- 儲存：200GB volume ≈ **$14/月**（$0.07/GB），比 v1 多 $7/月，但避免「裝不下→重裝」的時間浪費。

### 斷路器（硬性）

1. 每部片設定 `max_gpu_hours`（預設 25h）；達到即 `runpodctl stop pod` 並推 Telegram。
2. 每 10 鏡檢查累計成本，超過預估 120% 暫停要求批准。
3. 禁止自動加 GPU、加 volume、升級方案。
4. 任務結束 15 分鐘內若無新任務，自動 stop pod（volume 保留）。

---

## 11. 持久化與終止（沿用 v1，補強）

- Terminate 前：DB dump、rsync 輸出、checksum 驗證、確認無 running job。
- 備份到 Mac 外接碟 + S3/B2（`rclone`，帶 checksum）。
- **Stop ≠ 免費**：volume 持續計費；不用時考慮把冷模型移回本機或刪除。
- 保留 `reports/deployment_summary.md` 與 `model_inventory.json` 於 volume 與 Mac 各一份。

---

## 12. 驗收（分階段，不等到最後）

**Gate 0**：環境與授權清單完成。
**Gate 1**：1 鏡垂直切片達標（時間/VRAM/口型/相似度）。
**Gate 2**：10 鏡批次完成，角色一致性 ≥ 0.7，QC 自動淘汰率 > 50%。
**Gate 3**：60 鏡完成、混音達 -16 LUFS、全片可播放、成本 ≤ 預算 120%。

---

## 13. 風險與 Fallback

| 風險 | 觸發條件 | Fallback |
|---|---|---|
| LTX-2.3 OOM | VRAM > 23GB | 降 576p、6-bit、縮短到 4 秒 |
| 720p 品質不足 | 放大後模糊 | 換 4× upscale（Real-ESRGAN）或改 5090 32GB |
| 口型不穩 | 偏移 > 80ms | 換 MuseTalk（速度）或 Wav2Lip（穩定） |
| 角色不一致 | 相似度 < 0.6 比例 > 30% | 改訓 LoRA；仍不夠就換 PuLID + 固定 seed |
| 成本超支 | > 25 GPU 小時 | 停 pod，改用 A100 80GB 重算（單價高但時數少） |
| 授權問題 | 商用需求 | FLUX→Schnell、LTX→確認商用條款或換模型 |

---

## 14. 給 OpenCode 的執行方式（修正 v1 的模糊點）

1. 在 Mac 上以 SSH tunnel 連 Pod：`ssh -L 8188:127.0.0.1:8188 root@pod`。
2. 所有安裝與生成用 repo 內的 idempotent 腳本（`scripts/`），不靠互動指令。
3. 每個 Phase 結束輸出報告並停下來等批准；**不得跨 Gate 自動前進**。
4. 任何付費動作（建 volume、升級、加 GPU）一律先問。
