---
name: manga-voice
description: 把 script.md 的「配音對照」逐句用 mlx-audio（Kokoro 中文）轉語音，產出 out/voice 與 manifest。當使用者說「配音」「生語音」「TTS」「台詞轉音檔」時使用。
---

# 配音生成（mlx-audio / Kokoro）

## 指令
```bash
cd ~/CCProject/manga-ep1
~/.venvs/audio/bin/python scripts/gen_voice.py --shots SC-06,SC-07
```
- 全跑：省略 `--shots`；重生：`--force`。
- 輸出：`out/voice/{SC-xx}_{序號}.wav` ＋ `out/voice/manifest.json`（含每句 offset 與 duration，供 `manga-assemble` 對時間軸）。

## 規則
- 聲音對應在 `scripts/gen_voice.py` 的 `DEFAULT_VOICES`（洪成益→zm_yunjian、周慧青→zf_xiaobei、林意芳→zf_xiaoni、洪棠→zf_xiaoxiao…）；新增角色要補對應。
- 台詞文字只從 script.md 的配音表取，**不自行改寫**。
- 環境已備：`~/.venvs/audio`（mlx-audio + misaki[zh]）；缺 `misaki[zh]` 中文會靜默不出檔。
