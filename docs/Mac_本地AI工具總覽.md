# Mac 本地 AI 工具總覽

2026-12-08 建立。盤點這台 Mac mini（M4 / 16 GB / 229 GB）上所有本地 AI 工具，避免日後清理時誤刪。

---

## 一、總表

| App | 類別 | 跑什麼 | 大小 | 資料位置 | 目前狀態 |
|---|---|---|---|---|---|
| **Magnitude** 0.3.20 | 推論引擎（文字） | 本地 LLM（GGUF，MoE 串流） | App 439 MB | `~/Library/Application Support` + 模型在**外接碟** | 未執行（要用再開） |
| **Bionic** 1.2.5 | AI Agent（LM Studio 家族） | 本地模型＋LM Studio Cloud | App 760 MB | `~/.lmstudio`（**已 symlink 到外接碟**） | **常駐服務**（托盤） |
| **Phosphene** 5.0.104 | 本地 AI 影片（MLX） | **LTX-2.5、MiniMax H3**（影片＋音效＋對嘴＋角色 LoRA） | App 75 MB＋資料 **6.0 GB** | `~/Library/Application Support/Phosphene` | 未執行 |
| **ToonFlow** | AI 短劇／動畫漫畫製作 | 劇本→分鏡→圖→影片（可接 Atlas Cloud） | App 241 MB | 未見資料目錄 | 未執行 |
| **Draw Things** | 本地影像生成 | SDXL、動漫模型、SkyReels i2v | App | 模型**已搬到外接碟**（symlink） | 未執行 |
| qmd（CLI） | 查詢擴展 | 1.7B GGUF | 1.2 GB | `~/.cache/qmd` | 指令可用 |

> Ollama：**這台 Mac 沒有安裝**（VM 上才有）。

---

## 二、這四套跟 `manga-ep1` 的關係

專業分工其實已經齊了：

```
劇本        → 主 session（LLM/API）或本地 Magnitude 35B
分鏡/美術    → Draw Things（SDXL 動漫）、ToonFlow（分鏡＋無限畫布）
影片        → Phosphene（MiniMax H3 本地跑，帶音效與對嘴）← 最關鍵
後製/剪輯    → ffmpeg（既有腳本）
```

**Phosphene 值得注意**：它就是「MiniMax H3 在 Mac 上用 MLX 跑」的現成 App，官方說 M1–M5、**16 GB 起**。我們之前在 Colab/VM 上折騰的 H3，這台其實有原生解法。

**ToonFlow** 是開源短劇製作平台（劇本→分鏡→生成），跟 `manga-ep1` 的流程重疊度高，可當參考或直接採用。

---

## 三、模型存放（全部在外接碟）

| 工具 | 路徑 | 實體位置 |
|---|---|---|
| Magnitude | `~/.magnitude/config.json` → `modelsDirectory` | `/Volumes/1TOWC/magnitude-models`（25 GB） |
| Bionic / LM Studio | `~/.lmstudio/models`（symlink） | `/Volumes/1TOWC/lmstudio-models` |
| Draw Things | `~/Library/Containers/com.liuliu.draw-things/Data/Documents/Models`（symlink） | `/Volumes/1TOWC/DrawThings-Models`（18 GB） |

⚠️ **外接碟要插著**，拔掉後這三個工具都會找不到模型。

---

## 四、清理時的注意事項（別再犯）

| 不要做的事 | 原因 |
|---|---|
| 看到 `lmstudio/extensions/backends/llama.cpp` 程序就殺 | **那是 Bionic 的推論引擎**，不是孤兒（2026-12-08 曾誤殺，導致 Bionic 模型載入中斷） |
| 刪 `~/.lmstudio/models` | Bionic 的模型庫（曾誤刪 8 GB） |
| 刪 `~/Library/Application Support/Phosphene/{app,runtime}` | 那是 Phosphene 的 MLX 執行環境（5.7 GB），刪了要重裝 |
| 把 `Models` symlink 當成檔案刪 | Draw Things 的 18 GB 模型全在外接碟 |

安全的清理目標：`~/.cache/`、`/tmp`、`~/Downloads` 的舊安裝檔。

---

## 五、怎麼開關

| App | 啟動 | 停止 |
|---|---|---|
| Magnitude | 開 App（或用 `scripts/magnitude-ctl.sh start`） | ⌘Q（或用 `... stop`） |
| Bionic | 常駐托盤，點圖示 | 托盤 → Quit |
| Phosphene | 開 App，選模型後 Generate | 關視窗即釋放記憶體 |
| ToonFlow | 開 App | 關閉 |
| Draw Things | 開 App（需外接碟在） | 關閉 |

---

## 六、記憶體現實（16 GB）

| 情況 | 可用記憶體 | 能不能跑 |
|---|---|---|
| 只開瀏覽器＋一般程式 | 7–8 GB | ✅ Magnitude 35B（需 4.9 GB） |
| 開 Phosphene 跑 H3 影片 | 幾乎吃滿 | ⚠️ 其他 App 要關 |
| Bionic 載入模型＋Magnitude 同時 | 不足 | ❌ 一次只跑一套 |

**原則：一次只用一套大模型。**
