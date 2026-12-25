# CCProject 專案設定（2026-12-25 精簡為索引）

## 探索與判斷
- **先查 knowledge graph**：`code-review-graph` MCP（`semantic_search_nodes` / `query_graph` / `detect_changes` / `get_review_context` / `get_impact_radius` / `get_affected_flows`）再用 Grep/Glob/Read；完整工具表見 `.claude/brain/project-playbook.md`。
- **Jev**（`jev_verify` / `jev_screen` / `jev_find`）：只給封閉結構化判斷（驗證、篩選、分類、排序、是非＋機率），信心 ≥0.9 採納；不生成文字或寫程式。

## 工作方式
- 主 session 當指揮台：需要 Steven 判斷的留主對話；明確、獨立、無人值守的才派子 agent（可並行）；>30 分鐘大批量用 `agent-orchestrator`。
- 開工前讀 `~/CCProject/TODO.md`；派工後彙整結果並更新狀態欄。
- **執行前報時**：還沒決定先問；已決定直接做，只報「大概多久／會得到什麼／放哪裡」；超出預期（時間翻倍、不可逆、要花錢）停下來回報。

## 會讓機器變卡的任務先問
16 GB RAM，平常可用 5–7 GB。跑模型／影像前先查 `vm_stat | awk '/Pages free/{f=$3} /Pages inactive/{i=$3} END{printf "可用 %.1f GB\n", (f+i)*16384/1073741824}'`。
負載 >可用 1.5 倍、多程式併開、長時間滿載或大量讀寫磁碟 → 先問，講清記憶體、卡多久、替代方案。實測表見 `~/.claude/brain/playbooks/environment.md`。

## AOCI（command-center）
索引只含 `command-center/`（`aoci.txt` / `aoci.meta.txt` / `aoci.code.txt`）。全貌用 `aoci_overview` 或讀 `aoci.code.txt`；改完呼叫 `aoci_maintain` → `aoci_update_entry`；只查不改不維護；不要手改索引格式。**規格以 `aoci --help` 與工具回傳為準。**

## 按需讀取
- `.claude/brain/project-playbook.md`：graph 工具表、Jev 時機、分流規則、AOCI 細節
- `~/.claude/brain/README.md`：個人脈絡與全域 SOP 索引
