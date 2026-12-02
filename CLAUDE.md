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

### 不要做的事

- 不要把所有工作都擠在主 session 串行執行
- 不要為了「看起來有在做事」而派無意義的 agent
- 不要在依賴未滿足時派工（例如角色卡沒定案就派分鏡）
