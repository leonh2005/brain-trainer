<!-- code-review-graph MCP tools -->
## MCP Tools: code-review-graph

**IMPORTANT: This project has a knowledge graph. ALWAYS use the
code-review-graph MCP tools BEFORE using Grep/Glob/Read to explore
the codebase.** The graph is faster, cheaper (fewer tokens), and gives
you structural context (callers, dependents, test coverage) that file
scanning cannot.

### When to use graph tools FIRST

- **Exploring code**: `semantic_search_nodes` or `query_graph` instead of Grep
- **Understanding impact**: `get_impact_radius` instead of manually tracing imports
- **Code review**: `detect_changes` + `get_review_context` instead of reading entire files
- **Finding relationships**: `query_graph` with callers_of/callees_of/imports_of/tests_for
- **Architecture questions**: `get_architecture_overview` + `list_communities`

Fall back to Grep/Glob/Read **only** when the graph doesn't cover what you need.

### Key Tools

| Tool | Use when |
|------|----------|
| `detect_changes` | Reviewing code changes — gives risk-scored analysis |
| `get_review_context` | Need source snippets for review — token-efficient |
| `get_impact_radius` | Understanding blast radius of a change |
| `get_affected_flows` | Finding which execution paths are impacted |
| `query_graph` | Tracing callers, callees, imports, tests, dependencies |
| `semantic_search_nodes` | Finding functions/classes by name or keyword |
| `get_architecture_overview` | Understanding high-level codebase structure |
| `refactor_tool` | Planning renames, finding dead code |

### Workflow

1. The graph auto-updates on file changes (via hooks).
2. Use `detect_changes` for code review.
3. Use `get_affected_flows` to understand impact.
4. Use `query_graph` pattern="tests_for" to check coverage.

## Jev 判斷層（MCP: jev_verify / jev_screen / jev_find）

Jev（TypeSafe System One）是「快速、便宜、帶校準機率」的結構化判斷模型。官方定位：給它**狹窄、結構化的決策**（narrow, structured decisions），它不生成文字、不寫程式。

**該呼叫 Jev 的時機**（封閉判斷、不需文字解釋）：
- 驗證主張／事實（claim 有沒有證據支持）
- 內容篩選（大量項目裡挑符合條件的）
- 分類／標記（多空、相關性、類別歸屬）
- 排序／re-rank 候選
- 是非判斷 + 機率

**不該用 Jev**：
- 生成文字、理由、摘要 → 用 DeepSeek/Groq
- 寫程式、長程推理、agent 動作 → 直接做

**門檻**：Jev 回傳機率分布 → 信心 ≥0.9 直接採納，偏低則轉人工或再問一次。

## 工作方式：主 session 當指揮台

一個 session 一個 turn 只能做一件事，但**可以同時派多個子 agent 在後台並行**。
所有工作照這條原則分流，不要因為習慣而全部串行處理。

### 分流規則

| 任務類型 | 交給誰 | 判準 |
|---|---|---|
| 需要 Steven 判斷的（審美、取捨、方向） | 主 session 對話 | 我會需要問「這樣可以嗎」 |
| 明確、可無人值守、彼此獨立 | `Agent` 工具，**可一次派多個** | 做完不需要人中途介入 |
| 大批量、跑超過 30 分鐘 | `agent-orchestrator`：`cd ~/CCProject/agent-orchestrator && python3 cli.py add "任務" --cwd /路徑` | 長時間且無需判斷 |
| 需要來回討論 | 自己開 session | 有反覆調整的需求 |

**核心判準**：如果我需要問 Steven「這樣可以嗎」，這件事就不該派出去。

### 開工前

1. 讀 `~/CCProject/TODO.md`，確認哪些任務無依賴、可並行
2. **一次把能並行的都派出去**，不要一件做完才做下一件
3. 有依賴關係的照順序排，不要硬並行

### 派工後

- 主 session 保持可對話狀態，不阻塞等待
- 子 agent 完成後彙整結果回報，不要只轉貼原始輸出
- 更新 `TODO.md` 的狀態欄

## 執行前報時（2026-12-02 Steven 明定）

**先分清是「決策」還是「執行」：**

| 情況 | 做法 |
|---|---|
| **還沒決定要不要做** | 先問 — 這是決策 |
| **已經討論完、必須這樣做才能往下** | **直接做，只報「大概多久」** — Steven 會去安排別的事 |
| **執行中發現超出預期**（時間翻倍、踩到不可逆風險、要花錢） | 停下來回報，再問 |

**報時間時講清楚**：大概多久（不確定給範圍）、會得到什麼、放哪裡。

**發現 Steven 對效果不清楚時**（問了兩次以上、指令很短但後果很大、提到不熟的名詞），先講效果再問要不要做。

判斷原則：**已經決定的事不要再問「要不要」，只要讓他知道「要多久」。**

## 會讓機器變卡的任務，執行前必須先問（2026-12-02 Steven 明定）

**這台機器：16 GB RAM，平常可用只剩 5–7 GB。**

**執行前先查**：
```bash
vm_stat | awk '/Pages free/{f=$3} /Pages inactive/{i=$3} END{printf "可用 %.1f GB\n", (f+i)*16384/1073741824}'
```

**觸發條件（任一成立就先問）**：
- 要載入的模型 / 資料總量 **超過可用記憶體的 1.5 倍**
- 會同時開多個吃記憶體的程式（模型 + 瀏覽器 + 服務）
- 會長時間讓 GPU/CPU 滿載（风扇狂轉、滑鼠卡頓）
- 會大量讀寫磁碟（大批檔案、影像編碼、swap 邊緣）

**問的時候講清楚**：
1. 要吃多少記憶體
2. 大概卡多久
3. **有沒有替代方案** — 降規格、移到 Colab、分批跑、先關掉其他程式

**實測數據（2026-12-02）**：
| 任務 | 需求 | 16 GB 機器上的結果 |
|---|---|---|
| SDXL fp16 832×1216（diffusers） | 約 9.5 GB | swap 爆到 22 GB，整台卡死 |
| ComfyUI + SDXL + CLIP Vision | 約 7.6 GB | 可用剩 2.3 GB，CPU 2% 卡在 swap |
| Wan 2.2 5B | 約 15.7 GB | 物理上跑不動 |
| Draw Things（Core ML 原生） | 約 5 GB | 順暢，65–86 秒/張 |

**結論**：同樣的事在 Draw Things 上很順、在 diffusers 上會卡死 — **先看有沒有原生優化的工具**，再考慮硬上。

## AOCI 倉庫認知（試點：command-center）

本 repo 有 AOCI 索引，範圍只含 `command-center/`。索引是「每檔一行」的 F/R/A/S 地圖，檔案為 `aoci.txt`、`aoci.meta.txt`、`aoci.code.txt`。

- **要全貌時**：呼叫 `aoci_overview`，或直接讀 `aoci.code.txt`（約 3 千 token）。
- **改完 `command-center/` 的檔案後**：呼叫 `aoci_maintain` 領取待更新批次，依回傳創作 Entry，再用 `aoci_update_entry` 提交。
- **只查不改**：不需要維護。
- **不要手改** `aoci.*.txt` 的格式；欄位限制由 aoci 驗證。
- 索引與程式碼不一致時 `aoci verify` 會回報；不要為了消警告而編造語意。
- 完整規格以 `aoci --help`、`aoci index agent guide` 與工具回傳為準。
