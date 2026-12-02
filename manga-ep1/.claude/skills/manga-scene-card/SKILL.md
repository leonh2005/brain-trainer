---
name: manga-scene-card
description: 為分鏡生成無人場景空景卡（共用背景），讓同一場景的多個鏡頭長得一樣。當任務要出場景卡、空景、背景卡、分鏡共用背景，或場景顏色過飽和／構圖不對要重跑時使用。關鍵詞：場景卡、空景、背景卡、scene card、背景一致性、橙路、分鏡背景。
---

# 場景空景卡（橙路 AI 漫劇）

## 1. 用途

生成**無人**的空景，存進 `scenes/`，給分鏡共用。同一地點的所有鏡頭都引用同一張場景卡，避免 72 個鏡頭長出 72 種不同的石階。

輸出慣例：`scenes/{場景編號}_{名稱}.png`，16:9（1024×576）。分鏡與 `out/prompts_pack.md` 用「對應場景卡」指過來。

## 2. 前置條件

### 環境
- Python：`~/.venvs/studio/bin/python`（3.13.12）
- 已裝：torch 2.11.0（MPS）、diffusers 0.43.0、transformers 5.25.0、peft
- 生圖期間不要同時跑其他生成任務（16GB 統一記憶體）

### 模型（與角色卡同一組）

| 角色 | 路徑 | 大小 |
|---|---|---|
| 主模型 | `/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors` | 6.9GB |
| LoRA（Madoka／鮎川圓），weight **0.5** | `/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors` | 228MB |

> Draw Things 端的同組模型是 `candied_anime_illustriousxl_f16.ckpt` + `lora_2855081.safetensors`（兩顆 LoRA md5 相同）。本 skill 的腳本走 diffusers，載入的是上表 ComfyUI 那份。
> 角色卡是另一條路線、建議 832×1216（直式）；本 skill 的場景卡固定 1024×576（16:9），兩者不要混用。

## 3. 執行步驟

全部場景重跑：

```bash
~/.venvs/studio/bin/python \
  ~/CCProject/manga-ep1/.claude/skills/manga-scene-card/scripts/run_scene_cards.py
```

只跑單一場景（`only` 是檔名子字串比對）：

```bash
~/.venvs/studio/bin/python \
  ~/CCProject/manga-ep1/.claude/skills/manga-scene-card/scripts/run_scene_cards.py 27_schoolback
```

輸出固定寫到 `~/CCProject/manga-ep1/scenes/{name}.png`，同名覆蓋。

改 prompt／修已知缺陷時，直接編輯 skill 副本 `scripts/run_scene_cards.py` 裡的 `STYLE`、`NEG`、`SCENES` 三個常數（不要改 `/tmp` 原檔，它會被清掉）。

目前已產出五張：

| 檔名 | 場景 | 驗收重點 | 狀態 |
|---|---|---|---|
| `01_stairs.png` | 石階 | 長石階向上、樹蔭、蟬夏午後、石階上的斑駁光影 | 可用 |
| `19_classroom.png` | 教室 | 木桌成排、黑板、晨光光束＋粉筆灰 | 可用 |
| `27_schoolback.png` | 校舍後方 | **光線偏暗、陰影角落、鐵欄杆** | **構圖錯：出來是明亮走廊，待重跑** |
| `52_court.png` | 黃昏球場 | 球場、籃框、**直立圍欄**、長影 | **構圖錯：圍欄變成鋪在地上的網格，待重跑** |
| `67_nightstreet.png` | 夜間街道 | 校門、路燈、電線桿、深藍夜空 | 可用 |

## 4. 參數速查表

| 參數 | 實測值 | 說明 |
|---|---|---|
| 解析度 | **1024×576**（16:9） | 與既有分鏡、組裝比例一致 |
| LoRA weight | **0.5** | 實測值（角色卡那條路線用 0.7） |
| cfg | 7.5 | 腳本值 |
| steps | 28 | 腳本值 |
| 種子 | 20261210 | 固定；換場景不換種子，方便比較 |
| 正面風格尾巴 `STYLE` | `1980s retro anime background art, vintage anime, cel shading, flat colors, clean thin lineart, film grain, no people, empty scene, ...` | 強光詞（high contrast／dramatic／god rays）是過飽和元凶，見 §5 第 1 點 |
| 負面 `NEG` | 含 `people, person, character, human, figure, silhouette` 等 | 目前同時含 `muted colors, desaturated, dull`，與低飽和修法對衝，見 §5 第 1 點 |
| 場景數量 | 5 | 劇本目前用到 01／19／27／52／67 |

## 5. 已知的坑（實測）

1. **顏色過飽和**：`STYLE` 裡的 `high contrast, dramatic light and shadow`（再加上 `strong warm afternoon sunlight, golden light`、`god rays through leaves`）推太高。橙路的實際調性是**低飽和粉彩**，不是高對比。
   - 修法：`STYLE` 移除 `high contrast`、`dramatic light and shadow`，改成 `muted colors, subdued pastel palette, soft warm light, gentle contrast`。
   - **同時要清 `NEG`**：目前 `NEG` 寫著 `muted colors, desaturated`（還有 `dull`、`flat lighting`）——正面要 muted、負面又壓 muted，等於沒改。這幾個詞要一起拿掉。
   - 註：`scenes/` 現存五張是舊 prompt 的產物（2026-12-01 生成），仍是偏飽和版本；修法尚未套用重跑。
2. **強光詞會蓋掉場景自己的「偏暗」**：prompt 是 `f"{desc}, {STYLE}"` 串接，`STYLE` 接在描述後面。`27_schoolback` 的 desc 明明寫了 `dim afternoon light, shadowed corner`，實際出來仍被 `strong warm afternoon sunlight` 蓋成明亮走廊（實測）。修法是拿掉尾巴強光詞（同 §5 第 1 點），不是把 desc 的 dim 再寫大聲。
3. **`27_schoolback` 構圖錯，調色救不了**：劇本要「光線偏暗、陰影角落、鐵欄杆」，出來卻是明亮走廊。建議 desc 改成暗部主導並明寫欄杆：`dim shadowed school back alley, iron fence along concrete wall, overgrown bushes, weak afternoon light, dark corners, no direct sunlight, gloomy atmosphere`。**待重跑驗證。**
4. **`52_court` 圍欄變鋪地網格**：只寫 `chain link fence` 沒有幾何資訊，模型把網格紋理畫到地上。建議改成 `chain-link fence standing vertically along the court edge, metal posts and top rail, fence enclosing the court`。**待重跑驗證。**
5. **NEG 寫了 people 還是可能漏人影**：空景要逐張目視確認，尤其是遠景剪影與「一團像人的東西」。
6. **`no people` 是風格尾巴的一部分**：改 `STYLE` 時別把 `no people, empty scene` 一起刪掉。
7. **MPS 黑圖**：對 VAE 升 float32 或開 attention/vae slicing 會輸出全黑（PNG ~1.7KB）。目前腳本沒開，維持 fp16 原生即可。
8. **`/tmp` 的原始腳本會被清空**：常駐版本在 `.claude/skills/manga-scene-card/scripts/run_scene_cards.py`，一律用這份。

## 6. 驗證方式

1. **尺寸**：`sips -g pixelWidth -g pixelHeight scenes/<檔>.png` → 1024×576。
2. **檔案大小**：正常 800KB–1.1MB；若只剩幾 KB（黑圖約 1.7KB），重跑。
3. **無人**：整張圖看不到人形、剪影、手、背影。
4. **色調**：跟 `01_stairs.png` 並排比，應是低飽和粉彩、柔和對比；比它更艷就是還沒套修法。
5. **構圖驗收（逐場景）**：
   - `27_schoolback`：整體偏暗、有陰影角落、**看得到直立的鐵欄杆**
   - `52_court`：圍欄是**立起來的**，不是地上的網格；籃框在遠處
6. **跨鏡一致性**：同一場景的分鏡圖（`out/stills/`）應該都認得出是同一張背景卡的地點。
