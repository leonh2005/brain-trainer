---
name: manga-assemble
description: 用 ffmpeg 把分鏡圖（out/picks）依 storyboard 時長做運鏡／顆粒／調色並合成成片。當使用者說「合成」「組裝」「剪成片」「出影片」時使用。
---

# 成片組裝（ffmpeg 2.5D）

## 前置
- 動態：`out/i2v/clips/{SC-xx}.mp4`（Wan i2v 產物）**優先**；沒有才退回靜圖。
- 圖：`out/picks/{SC-xx}.png`（沒有就退用 `out/stills/{SC-xx}_1.png`）。
- 聲：`out/voice/manifest.json`（沒有則輸出靜音版）。
- 時長與運鏡：`storyboard.json` 的 `dur` / `motion` 欄位。

## 指令
```bash
cd ~/CCProject/manga-ep1
/usr/bin/python3 scripts/assemble.py                 # 全片
/usr/bin/python3 scripts/assemble.py --shots SC-01,SC-02
/usr/bin/python3 scripts/assemble.py --dry-run       # 先看 ffmpeg 指令
```
輸出：`out/final/ep01_<時間>.mp4`。

## 規則
- 運鏡映射在 `scripts/assemble.py` 的 `MOTION`（zoom_in/out、pan、tilt、static）；storyboard 出現新運鏡詞先補映射。
- 完成後用 `ffprobe` 驗證片長≈分鏡合計、解析度與音軌存在，再回報。
- 成品給使用者前附上檔案大小與秒數。
