# 橙路復刻 × Phosphene H3 — 生產流程

2026-12-08 建立。用 Mac 本機的 Phosphene（MiniMax H3，MLX）把 `kos-bible` 的資產變成影片。

---

## 一、實測基準（M4 / 16 GB）

| 設定 | 時間 | 規格 |
|---|---|---|
| H3 draft、3 秒、640×384 | **13.2 分鐘** | 73 帧、24fps、帶 AAC 音軌 |
| 官方 M4 Max 64GB 參考 | 1:21（512×288） | 記憶體與頻寬差距約 10 倍 |

**換算**：每 1 秒影片約 4.4 分鐘。

| 集長 | 鏡數（3 秒/鏡） | 估時 |
|---|---|---|
| 60 秒 | 20 | **4.4 小時** |
| 90 秒 | 30 | 6.6 小時 |
| 整段 74 鏡（kos-bible 全集） | 74 | 16 小時 |

→ **一集排一個晚上跑得完。**

---

## 二、生產鏈

```
kos-bible/shots.csv        ← 逐鏡表（時間、角色、景別、字幕）
        ↓ 選鏡 + 寫 prompt（角色錨點逐字貼）
kos-bible/refs/clean/*.png ← 首幀（去字幕，1440×900）
        ↓ phosphene video --engine h3 --quality draft --image <首幀>
out/phos/<鏡號>.mp4        ← 帶音軌的片段
        ↓ 抽格 QC（角色一致性、風格漂移）
        ↓ TTS 配音（gen_voice.py）＋ 對嘴
        ↓ 組裝：Editkin 時間軸（匯出時關字幕軌）或 ffmpeg（assemble.py）
        ↓ make_srt.py 產 .srt（不燒畫面 → B 案）
成片
```

**關鍵**：一律用 **i2v（首幀圖驅動）**，不要純文字生成 —— 首幀是動畫，模型才會維持賽璐璐風格與角色長相。

---

## 三、批次工具

`manga-ep1/scripts/phos_batch.py` ＋ manifest：

```bash
# 1. 先開 Phosphene App，等右上角顯示 Ready
# 2. 乾跑確認指令
python3 scripts/phos_batch.py phos_manifest_pilot.json --dry-run

# 3. 正式跑（可放著過夜；已完成的鏡會跳過）
python3 scripts/phos_batch.py phos_manifest_pilot.json --out out/phos
```

- 每鏡耗時寫入 `out/phos/timings.csv`
- 中斷後重跑會**跳過已完成的鏡**
- manifest 每筆：`id / image / prompt / seconds / quality`

Pilot 三鏡（kos-bible 建議）：`S24_park_hug`、`S73_bar_talk`、`S19_night_woods`。

---

## 四、prompt 公式（H3）

```
[風格] + [角色錨點，逐字貼] + [沉默] + [台詞（引號＋語言）] + [收尾沉默] + [環境音] + [鏡頭] + [光線]
```

範例（實測通過，Whisper 轉出「那是我的」）：

```
1980s anime cel animation, the girl looks at the camera in silence for a moment,
then says quietly in Mandarin: "那是我的。"
then falls silent, her mouth settling closed.
Room tone, light rain on the window.
static camera, flat cel shading, clean lineart
```

### 台詞規則（Phosphene 官方 PROMPTING.md，2026-09-07 實測）

| 規則 | 說明 | 不遵守的後果 |
|---|---|---|
| **台詞一定要寫進 prompt** | 用引號 + 指定語言 | 模型自己亂編 → **聽不懂的雜音**（實測踩過） |
| 一句話 ≤ 7 字／5 秒 | 語速約 2.5 字/秒 | 12 字的句子會溢出到下一拍，變成閉嘴旁白 |
| **台詞前留沉默** | `looks at the camera in silence for a moment, then says...` | 台詞放第一帧，對嘴沒有東西可對齊 |
| **台詞後寫沉默** | `then falls silent, her mouth settling closed` | 嘴一直動，講完還在做嘴型 |
| **要寫環境音** | `room tone, light rain on the window` | 音軌幾乎全空 |

### 其他規則

1. **風格放最前面**（`1980s anime cel animation`）
2. 角色只寫「看得出來的特徵」（髮色、髮型、服裝），不要寫心理狀態
3. **一次只給一個主要動作**（轉頭、擁抱、說話），不要兩個以上
4. 明寫 `static camera`（除非要運鏡，H3 對運鏡服從度中等）
5. 結尾固定 `flat cel shading, clean lineart`
6. **一個畫面只放一張人臉**：兩人同框會出現「兩張臉變成同一人」或換臉；對話用過肩／單人鏡處理
7. **不要字幕就寫 `no text on screen, no lettering, no subtitles`**（Steven 2026-12-08 決定：B 案，後期自己上字幕）
   —— 實測：prompt 有引號台詞時，H3 會在說話那幾秒把台詞燒成字幕；加這句可抑制
8. **首幀的構圖 = 成片的構圖**：首幀是背影，出來就是背影（看不到對嘴）；首幀是廣角三人，出來可能崩成三塊。選首幀比寫 prompt 重要

### 驗證方式（客觀，不靠耳朵）

```bash
ffmpeg -i out.mp4 -vn -ac 1 -ar 16000 /tmp/a.wav -y
~/.venvs/audio/bin/python -c "
import mlx_whisper
r=mlx_whisper.transcribe('/tmp/a.wav', path_or_hf_repo='mlx-community/whisper-large-v3-turbo', language='zh')
print(r['text'])"
```

轉出的文字要與 prompt 裡的台詞一致；不一致就是沒講對。

---

## 五、QC 檢查點（每鏡）

| 檢查 | 標準 |
|---|---|
| 角色一致 | 髮色／髮型／服裝與 refs 相同 |
| 風格一致 | 平塗、線條乾淨、沒有變成寫實 |
| 動作 | 只有一個主動作，沒有亂加 |
| 首尾 | 第一幀要接近原首幀（否則接戲會跳） |
| 音軌 | 有聲音；台詞之後用 TTS 對嘴 |

不合格就重跑（同 seed 附近的變化），或換更好的首幀。

---

## 六、成本與風險

| 項目 | 說明 |
|---|---|
| 金錢成本 | **0**（全本機） |
| 時間成本 | 3 秒鏡頭 13 分鐘 |
| 風險 1 | **風格漂移**：H3 偏寫實，首幀若不是動畫會跑掉 → 一定要 i2v |
| 風險 2 | **角色一致性**：跨鏡靠首幀；同一角色的所有首幀要來自同一組設定 |
| 風險 3 | **記憶體**：16 GB 很緊，跑之前關掉其他 App（實測時 Bionic 在跑仍可完成） |
| 風險 4 | 長度限制：H3 支援 3/5/10/15 秒，超過要分段再接 |

---

## 七、建議的推進順序

1. **Pilot 3 鏡**（S24 擁抱、S73 酒吧對話、S19 夜林）→ 驗證風格與角色
2. Pilot 過了 → 依 `shots.csv` 產一集全部鏡頭（夜間批次）
3. 配音：`gen_voice.py`（Kokoro）→ 對嘴
4. 交剪：`assemble.py`

---

## 八、後期：Editkin ＋ SRT（2026-12-11 實測）

Editkin 0.35.0 只做「組裝層」，不改善畫質。實測數據（M4 / 16 GB）：

| 項目 | 結果 |
|---|---|
| 匯入 | 3 支 640×384 秒進，時間軸自動排 |
| AI 字幕 | 內建 Whisper 190 MB，25 秒完成；台詞全對 |
| 匯出 | 9 秒片 31 秒完，1920×1080/24fps，**軟體編碼**（顯卡不支援） |
| 畫面 | 5:3 放 16:9 → 左右黑邊不裁切，等於放大 2.8 倍 |
| 記憶體 | 主程式 123 MB |

**規則**：

1. **匯出時一定要關掉字幕軌** —— 它會把字幕燒進畫面，違反 B 案。
2. SRT 不用它的（沒有 SRT 匯出，只有「腳本與文案」可複製純文字），改用本專案腳本：

```bash
cd manga-ep1
~/.venvs/audio/bin/python scripts/make_srt.py out/phos/成片.mp4
# → 同目錄同名 .srt（UTF-8 繁體，OpenCC s2twp）
```

- 實測 9 秒片 **3.1 秒**跑完；word_timestamps 收斂後誤差 < 0.4 秒
- 需要 `opencc-python-reimplemented`（已裝在 `~/.venvs/audio`）
- 驗證方式：Editkin 內建 ffmpeg 有 libass，可直接抽格確認
  `"/Applications/Editkin.app/Contents/Resources/runtime/ffmpeg" -i 片.mp4 -ss 1.5 -vf subtitles=片.srt -frames:v 1 out.png`

**不要期待它做的**：提升解析度、修角色一致性、修嘴型、縮短生成時間。

