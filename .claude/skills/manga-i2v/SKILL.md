---
name: manga-i2v
description: 把漫劇／短劇的分鏡圖用 Wan 2.2 轉成動態影片。當要把 out/picks 的定稿圖逐鏡生成 i2v、組 i2v 提示詞、批次跑 Wan 2.2 時使用。適用任何專案（讀該專案的 storyboard.json），不限橙路。
---

# manga-i2v：分鏡圖轉影片（Wan 2.2 本機）

前置：該專案已有 `storyboard.json`（含 `assets` registry）與挑好的圖 `out/picks/SC-xx.png`。

## 三步

```bash
SKILL=~/CCProject/.claude/skills/manga-i2v

# 1) 組提示詞 → <root>/prompts/shots/SC-xx.txt（71 鏡約 1 秒）
python3 $SKILL/scripts/build_prompts.py --root ~/CCProject/manga-ep1

# 2) 逐鏡生成（每支 2 秒片約 18 分鐘，M4 16GB）
python3 $SKILL/scripts/run_wan.py --root ~/CCProject/manga-ep1 --shot SC-05

# 3) 產物在 ComfyUI output/wan_SC-05_*.mp4
```

風格尾段不同專案可覆蓋：`build_prompts.py --style "3D render, pixar style"`。

## storyboard.json 必要 schema

```json
{
  "style": "...",
  "assets": {
    "characters": {"圖1": {"name": "...", "anchor": "英文外觀錨點（原樣進提示詞）"}},
    "scenes":     {"@場景1": {"name": "中文名", "en": "英文場景描述", "ref": "scenes/01_xx.png"}},
    "props":      {"@道具1": {"name": "...", "anchor": "英文道具錨點"}}
  },
  "shots": [
    {"id": "SC-05", "dur": 3, "type": "close", "motion": "static",
     "visual": "英文動作描述", "dialogue": null,
     "scene": "@場景1", "chars": ["圖1"], "props": ["@道具1"]}
  ]
}
```

`chars`／`scene`／`props` 為選填但強烈建議——沒有 `assets` registry 時提示詞只剩 visual，角色會飄。
編號規則：角色 `圖N`、場景 `@場景N`、道具 `@道具N`，跨鏡跨集複用同一編號，不得重編。

## 提示詞六維（build_prompts.py 自動套通用層）

資產錨點 → 場景 → 進行式動作 → 重力回饋 → 生理應激 → 光影 → 相機 → 風格。
完整規則與範例見 `references/prompt-template.md`。

自動版是通用層；**動作鏡與特效鏡**（巴掌、慢動作、光暈等）要人工改 `prompts/shots/SC-xx.txt` 再跑。

## 動作—反應原則（來自 XiaoLuo 拉片方法論）

- action 鏡：寫「正在發生的動作」，收在動作中段
- reaction 鏡：重心放生理應激（瞳孔、睫毛、喉結、指節、重心），動作只當背景
- 反應鏡不遞迴

## 已知限制

- M4 16GB：832×480、49 帧（≈2s @24fps）、20 步 = **18.2 分鐘/支**；121 帧（≈5s）未實測
- 幀數用 `--frames` 調；`dur` 4-5 秒的鏡要 121 幀
- 模型：`Wan2.2-TI2V-5B-Q6_K.gguf` + `umt5_xxl_fp8` + `wan2.2_vae`（ComfyUI-GGUF 節點）
