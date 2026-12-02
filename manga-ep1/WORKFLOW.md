# 橙路 EP1 整合工作流（2026-12-02 建立）

> 兩條路線合併結果：**主線＝本機 M4（快）、備援＝雲端 GPU／Toonflow（真動態與試鏡）**。
> 規劃層（劇本、角色、分鏡）沿用既有資產＋ shuohao-skills，不重做。

## 主線（本機 M4 16GB，一支 4 秒鏡頭全流程約 3–5 分鐘）

| 步驟 | 工具 | 指令／skill | 輸出 |
|---|---|---|---|
| 1. 劇本 | `script.md`（既有）或 `novel-script` skill | — | `script.md` |
| 2. 分鏡 | `storyboard.json`（既有）或 `novel-storyboard` skill | — | `storyboard.json`（含 dur／motion／visual） |
| 3. 生圖 | diffusers SDXL+LoRA on MPS | skill `manga-stills` → `~/.venvs/studio/bin/python scripts/gen_stills.py` | `out/stills/{SC-xx}_{n}.png` |
| 4. 挑圖 | Claude 看圖 | skill `manga-qc` | `out/picks/{SC-xx}.png` |
| 5. 配音 | mlx-audio（Kokoro zh） | skill `manga-voice` → `~/.venvs/audio/bin/python scripts/gen_voice.py` | `out/voice/*.wav`＋`manifest.json` |
| 6. 真動態（可選） | Wan 2.2 i2v @ Colab/Kaggle T4 | `out/i2v/colab_batch_cell.py`（貼進 Colab） | `out/i2v/clips/{SC-xx}.mp4` |
| 7. 組裝 | ffmpeg（**有 i2v 片用片、沒有退回靜圖運鏡**） | skill `manga-assemble` → `/usr/bin/python3 scripts/assemble.py` | `out/final/ep01_*.mp4` |

- 比例預設 1024×576（與既有場景卡一致）；要 4:3 復古電視比例：`gen_stills.py --size 1024x768`。
- 場景卡 `scenes/*.png`、角色參考 `chars/hong-chengyi/` 是 QC 與生圖的一致性基準。

## 備援／互補（真動態與試鏡）

- **關鍵鏡頭 i2v**：Kaggle T4 跑 Wan 2.2（`wan_i2v_colab.ipynb`，GPU 免費額度）。
- **Toonflow 試鏡台**：`~/CCProject/toonflow-manga-ep1`（畫布1，SC-01～05 節點，供應商 `comfyui` v2.0.2 接本機 VM ComfyUI 18188）。LTX 在 4 核 CPU 上只適合低解析度草稿，正式版不上這條。

## 環境

| 用途 | 位置 |
|---|---|
| 生圖 | `~/.venvs/studio`（torch 2.11 MPS、diffusers 0.43、peft 已裝） |
| 配音 | `~/.venvs/audio`（mlx-audio 0.6.9＋misaki[zh]） |
| 模型 | `/Volumes/1TOWC/ComfyUI/models/`：`illustrious-xl-v1.0.safetensors`、`madoka_xl.safetensors` |
| 驗證截圖 | `verify/YYYY-MM-DD_描述.png`（Claude 產生，不放桌面） |

## 已知坑（實測）

0. **交付定義**：「影片成品」＝真動態 i2v；`assemble` 的靜圖運鏡版只是毛片/預覽，交付時必須標明「毛片」。角色比對以使用者提供的原作截圖或本人照片為準。

1. **MPS 黑圖**：在 MPS 上對 VAE 升 float32 或開 attention/vae slicing → 輸出全黑（1.7KB PNG）。維持 fp16 原生即可。
2. **storyboard 指到的模型不在碟上**：`candied_anime_illustriousxl_f16.ckpt`、`lora_2855081.safetensors` 不存在；`gen_stills.py` 會自動回退到 illustrious/madoka 並印警告。
3. `assemble.py` 跑在系統 `/usr/bin/python3`（3.9）：已加 `from __future__ import annotations`。
4. 16GB 統一記憶體：生圖與其他生成任務（DT、其他 session）不要同時跑。
5. Kokoro 缺 `misaki[zh]` 時**靜默不出檔**（只有 --verbose 才看到錯誤）。
6. **Draw Things API 不會持久化**：每次重啟 App 後要手動到「設定→高級→HTTP API 伺服器」把 Server Online 打開（DT 的紅色＝關，與 iOS 相反），並確認 `nc -z 127.0.0.1 7859` 通過再批次。
