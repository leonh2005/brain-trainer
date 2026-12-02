---
name: manga-stills
description: 用本機 MPS（SDXL + LoRA）依 storyboard.json 批量生成漫劇分鏡幀。當使用者說「出圖」「跑分鏡圖」「補圖」「重畫 SC-xx」時使用。
---

# 漫劇分鏡生圖（本機 M4）

## 前置檢查
1. 外接碟模型要在：`/Volumes/1TOWC/ComfyUI/models/{checkpoints,loras}`。
2. 16GB 統一記憶體：**不要**與其他生成任務（TTS 之外的重任務、其他 session 的 DT/ComfyUI）同時跑。
3. 模型與 LoRA 由 `storyboard.json` 頂層 `lora` 區塊決定（base_model / model / weight），不自行改寫。

## 指令
```bash
cd ~/CCProject/manga-ep1
~/.venvs/studio/bin/python scripts/gen_stills.py --shots SC-01,SC-02 --candidates 3
```
- 全跑：省略 `--shots`；重生：加 `--force`；比例：`--size 1024x768`（預設 1024x576，與既有場景卡一致）。

## 規則
- 提示詞一律用 `storyboard.json` 的 `visual` 欄位＋style，**角色描述逐字沿用，不得改寫**（一致性）。
- 一次最多 10 鏡；跑完回報進度再繼續。
- 同一鏡連續失敗 3 次 → 記到 `out/failed.md` 並跳過。
- 完成後改用 `manga-qc` 挑圖。
- **實測坑**：MPS 上不要對 VAE 升 float32、不要開 attention/vae slicing → 會出全黑圖（約 1.7KB PNG），維持 fp16 原生；storyboard 指定的模型不在外接碟時，腳本會自動回退 illustrious/madoka。
