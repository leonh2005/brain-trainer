# CCProject 專案劇本（按需讀取）

## code-review-graph MCP
探索或審查程式碼前先用 knowledge graph：`semantic_search_nodes`／`query_graph`／`detect_changes`／`get_review_context`／`get_impact_radius`／`get_affected_flows`；不足時才退回 Grep/Glob/Read。
常用：`detect_changes`（review）、`get_affected_flows`（影響路徑）、`query_graph pattern="tests_for"`（覆蓋率）。

## Jev 判斷層（jev_verify / jev_screen / jev_find）
適合封閉、結構化判斷：驗證主張、內容篩選、分類標記、排序、是非＋機率。**不適合**生成文字、寫程式、長程推理。
信心 ≥0.9 直接採納，偏低轉人工或再問一次。

## 主 session 當指揮台
| 任務類型 | 交給誰 | 判準 |
|---|---|---|
| 需要 Steven 判斷（審美、取捨、方向） | 主 session 對話 | 我會需要問「這樣可以嗎」 |
| 明確、可無人值守、彼此獨立 | 子 agent，可一次派多個 | 做完不需中途介入 |
| 大批量、跑超過 30 分鐘 | `agent-orchestrator`：`cd ~/CCProject/agent-orchestrator && python3 cli.py add "任務" --cwd /路徑` | 長時間且無需判斷 |
| 需要來回討論 | 自己開 session | 有反覆調整需求 |

核心判準：**需要問 Steven「這樣可以嗎」的事就不該派出去**。
開工前讀 `~/CCProject/TODO.md` 找無依賴可並行項；一次派完；派工後主 session 保持可對話，子 agent 完成後彙整而非轉貼原始輸出，並更新 `TODO.md`。

## AOCI 倉庫認知（試點：command-center）
索引範圍只含 `command-center/`，檔案 `aoci.txt`、`aoci.meta.txt`、`aoci.code.txt`（每檔一行 F/R/A/S 地圖）。
- 要全貌：呼叫 `aoci_overview` 或讀 `aoci.code.txt`（約 3 千 token）。
- 改完 `command-center/` 檔案：呼叫 `aoci_maintain` 領取批次，依回傳創作 Entry，再用 `aoci_update_entry` 提交。
- 只查不改：不需維護；不要手改 `aoci.*.txt` 格式；索引與程式碼不一致時 `aoci verify` 會回報，不要為消警告編造語意。
- 完整規格以 `aoci --help`、`aoci index agent guide` 為準。
