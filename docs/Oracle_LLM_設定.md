# Oracle A1 24G 本地 LLM 設定（無審核模型）

2026-12-08 建立。這台是 Oracle Cloud 免費層 **A1（ARM）**，跑 Qwen3-30B-A3B abliterated，供手機／外網詢問使用。

---

## 一、機器規格

| 項目 | 值 |
|---|---|
| 主機 | `ocacleVM24G`（`161.33.42.181`，SSH port **4546**） |
| 架構 | aarch64（ARM），**4 核** |
| 記憶體 | 23 GB（模型吃 15 GB，剩 7–8 GB） |
| GPU | ❌ 無（純 CPU） |
| 磁碟 | 48 GB（模型 14 GB） |

---

## 二、安裝了什麼

| 元件 | 版本／位置 | 用途 |
|---|---|---|
| Ollama | 0.40.21，systemd `ollama.service` | 推論引擎 |
| 模型 | `qwen3-abl`（= Huihui-Qwen3-30B-A3B-Instruct-2507-abliterated Q3_K_M，14 GB） | 無審核 Q&A |
| 代理 | `/home/ubuntu/ollama_proxy.py`，systemd `ollama-proxy.service`，port **8081** | OpenAI 相容 + 思考模式切換 |
| **Open WebUI** | 0.14.0，venv `~/owui-venv`，systemd `open-webui.service`，port **8082** | **網頁聊天介面（手機直接用）** |
| Tailscale | 1.106.4，`tailscale up --ssh` | 私有網路存取 |
| ffmpeg 等 | 系統套件 | 一般工具 |

> 三個服務的關係：`WebUI(8082)` → `proxy(8081)` → `ollama(11434)` → 模型。
> **WebUI 必須走 8081，不能直連 11434**（原因見第六節）。

### 已停用的東西（不要再開）

| 項目 | 狀態 | 說明 |
|---|---|---|
| `comfyui.service` | **disabled / inactive**（2026-12-08） | 12/4 在 VM 上跑 ComfyUI 的殘留，`/mnt/data/ComfyUI` 已刪除。service 檔還在 `/etc/systemd/system/comfyui.service`，`Restart=always` 會讓它每 10 秒重啟失敗一次，**不要重新 enable** |
| `ray-demo` / `ray-demo-venv` | 已刪除 | 舊測試環境，程序已停 |
| `ray-head.service`（user unit） | **已重建**（2026-12-27） | 原因：`/home/ubuntu/ray-demo-venv` 被刪，ExecStart 報 203/EXEC，auto-restart 31 萬次。現已用 ray 2.40.0 重建 venv，服務 active、Linger 開啟；6379／10001 在聽。Mac 端 `ray://127.0.0.1:10001` 測試通過 |
| `/mnt/data/ComfyUI` | 已刪除（21 GB） | LTXV 13B、SDXL、t5-xxl 等測試模型 |

> ⚠️ **8188 不是 ComfyUI** —— 那是 `nginx` 在聽（其他服務的 reverse proxy），不要誤關。

### 磁碟配置（容易搞錯）

| 掛載點 | 裝置 | 大小 | 用途 |
|---|---|---|---|
| `/` | `/dev/sda1` | 48 GB | 系統＋venv＋模型快取（約 17 GB 可用） |
| **`/mnt/data`** | **`/dev/sdb`** | **101 GB** | **獨立資料碟**（約 95 GB 可用）—— 刪這裡的東西不會讓 `/` 變多 |

> Oracle Always Free 的 block storage 上限 **200 GB**，目前已滿（資料碟 103 + 兩顆開機碟 47 + 50），**無法免費再擴**。

### Ollama 的 systemd 覆寫設定
`/etc/systemd/system/ollama.service.d/override.conf`：

```ini
[Service]
Environment="OLLAMA_KEEP_ALIVE=-1"        # 模型常駐，不因閒置卸載
Environment="OLLAMA_CONTEXT_LENGTH=8192"  # context 8k（預設 4096）
Environment="OLLAMA_NUM_PARALLEL=1"       # 4 核跑不了並行
Environment="OLLAMA_LOAD_TIMEOUT=15m"     # 冷載入要 5 分鐘，預設會超時失敗
Environment="OLLAMA_HOST=0.0.0.0:11434"   # 綁全介面（靠防火牆＋Tailscale 擋）
```

> ⚠️ `OLLAMA_LOAD_TIMEOUT` 不能省：冷載入 14 GB 要約 **295 秒**，預設等待時間會讓第一次請求失敗。

---

## 三、連線方式

### 手機／電腦要先連 Tailscale

| 位址 | 只在哪裡有效 |
|---|---|
| `100.75.224.33` | **只有連上 Tailscale 才通**（tailnet 私有 IP） |
| `161.33.42.181` | 公網，但防火牆只開 80/443/8188/4546 → **8081/11434 進不來** |

**Android 必關兩個設定**，否則連上 Tailscale 會斷掉其他連線：
1. 設定 → 網路與網際網路 → VPN → Tailscale → 關「**封鎖未經 VPN 的連線**」
2. Tailscale App → 設定 → 關「**Use Tailscale DNS settings**」

### 客戶端設定

#### 方式 1：Open WebUI（推薦，手機不用裝 App）

```
網址：http://100.75.224.33:8082
```

- 不用註冊、不用登入（`WEBUI_AUTH=False`）
- 打開就是聊天介面，模型已預設 `qwen3-abl:latest`
- 實測：中文問題 **18 秒**回完（prompt 約 318 token）

#### 方式 2：Chatbox 等 OpenAI 相容 App

```
Base URL : http://100.75.224.33:8081/v1
API Key  : local        （Ollama 不驗證，隨便填）
模型      : qwen3-abl         ← 一般詢問
            qwen3-abl-think   ← 需要推理時（先思考再回答）
```

> ⚠️ Chatbox 曾因兩個相容性問題無法使用（已修在代理裡，見第六節）。
> 若仍異常，優先改用 Open WebUI。

> 直接連 `11434` 也可以，但 thinking 模型的答案會放在 `reasoning` 欄位、`content` 空白，
> 多數 App 會顯示「沒有回覆」。**一律走 8081 代理**。

---

## 四、思考模式切換

三種方式，優先序：body > header > 模型名稱後綴。

| 方式 | 寫法 |
|---|---|
| 模型名稱後綴（App 最方便） | `qwen3-abl-think` |
| HTTP header | `X-Think: 1` / `X-Think: 0` |
| 請求 body | `"think": true` / `false` |

回應格式：
- `message.content` → 答案
- `message.reasoning_content` → 思考過程（串流時為 `delta.reasoning_content`）

⚠️ 用 `-think` 時，思考階段**不會有畫面**：200 token 思考 ≈ 17 秒才開始出字。App 看起來像卡住，其實在跑。

---

## 四之二、上網搜尋（`-web`）

**模型本身不能上網**，是代理幫它查。2026-12-10 加入。

| 模型名稱 | 行為 |
|---|---|
| `qwen3-abl` | 一般回答（不看網路） |
| `qwen3-abl-think` | 先思考再回答 |
| **`qwen3-abl-web`** | **先用 DuckDuckGo 搜尋，把結果塞進 prompt，再回答並列來源** |

也可以用 header `X-Search: 1` 觸發。

### 實作方式
`ollama_proxy.py` 收到 `-web` 時：
1. 取最後一則 user 訊息當查詢
2. `ddgs` 抓 4 筆結果（標題＋摘要＋網址）
3. 以 system message 注入：「只根據這些內容回答，最後列來源」
4. 再呼叫 Ollama

### Open WebUI 內建的網頁搜尋為什麼不能用（2026-12-10 實測）
| 測試 | 結果 |
|---|---|
| SearXNG 指向公共實例 searx.be | 回答出現，但**沒有真的搜尋** |
| 把搜尋網址故意改成 `https://127.0.0.1:9` | 回答**一模一樣** → 證明沒去抓 |
原因：searx.be 對非瀏覽器請求回「Verifying your browser…」驗證頁，Open WebUI 抓不到結果卻不報錯。
→ 所以改用代理層的 `-web`，行為可驗證。

### 成本與限制
| 項目 | 數值 |
|---|---|
| 每次搜尋 | +3–8 秒 |
| 注入 token | 約 1,500–2,500（6 筆結果） |
| 總回答時間 | 約 20–40 秒 |
| **即時性（索引延遲）** | **摘要內容可能落後數小時到約 1 天** |

### 2026-12-10 修正：**預設每次都要搜尋**
Steven 要求「回答前一定要上網查」→ 代理已改成預設 `do_search=True`。

| 模型名稱 | 行為 |
|---|---|
| `qwen3-abl` | **預設先搜尋 6 筆再回答，並自動附來源** |
| `qwen3-abl-noweb` | 不搜尋（聊天、寫作用，快 3 倍） |
| `qwen3-abl-think` | 搜尋 + 思考 |

關閉：模型名稱加 `-noweb`，或 header `X-Search: 0` / `X-No-Search: 1`。

### 搜尋結果太少時會亂編（實測案例）
只搜到 **1 筆**結果時，模型仍自行補細節：

> Q：台北捷運現在有停駛嗎？
> A（1 筆結果）：台北捷運目前有停駛。板南線全線與中和新蘆線部分路段，19:00–23:00。
> → **整段是編的**

修正後（6 筆結果 + 硬規則「結果沒提到就回查無資料」+ 代理自動附來源）：

> A：台北捷運目前沒有停駛。營運班距依狀況調整，平日平均 3 至 5 分鐘一班…
> 來源：臺北大眾捷運股份有限公司｜營運燈號網頁 …（共 6 筆）

**結論：搜尋筆數 + 「不得用記憶補充」的硬規則 + 程式自動附來源，三者缺一不可。**

**「即時性約 1 天內」的意思是**：搜尋引擎只給你「它索引到的頁面摘要」，
新頁面或剛更新的內容要等爬蟲收錄；摘要也可能是快取版本。
- 靜態事實（景點、地址、歷史）→ 沒問題
- 天氣、股價、新聞這種每分鐘在變的 → **只能當「大致接近」，不能當報價**
- 要真正的即時數字 → 接官方 API（氣象署、證交所），不要靠搜尋

## 五、實測數據（2026-12-08）

| 指標 | 數值 |
|---|---|
| 冷載入 | **295 秒**（第一次載入 14 GB 到 RAM） |
| 常駐後 | 載入 0 秒（`KEEP_ALIVE=-1`） |
| 生成速度 | **12.2–12.4 tok/s** |
| prefill | 17.4 tok/s（貼 2000 字長文約等 2 分鐘） |
| 記憶體 | 模型 15 GB / 總 23 GB |
| 中文品質 | 繁體正確、術語正確；Q3 量化無明顯退化 |

---

## 六、常用指令

```bash
# 狀態
ssh -p 4546 -i ~/.ssh/oracle_line_bot ubuntu@161.33.42.181
systemctl status ollama ollama-proxy open-webui
ollama ps            # 目前載入的模型與到期時間（UNTIL = Forever）
ollama list

# 重啟
sudo systemctl restart ollama          # 會卸載模型，下次請求要等 5 分鐘
sudo systemctl restart ollama-proxy    # 只重啟代理，不影響模型
sudo systemctl restart open-webui      # 只重啟網頁介面

# 測試（在 VM 上）
curl -s http://127.0.0.1:8081/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen3-abl","messages":[{"role":"user","content":"你在嗎"}]}'

# 看代理 log
journalctl -u ollama-proxy -f
```

---

## 七、已知限制

| 限制 | 說明 | 對策 |
|---|---|---|
| 無 GPU | 4 核 ARM，12 tok/s 是上限 | 換機器才能突破 |
| 冷載入 5 分鐘 | 重開機或重啟 ollama 後要重新載入 | `KEEP_ALIVE=-1` 讓它常駐；非必要不重啟 |
| 長文很慢 | prefill 17 tok/s | 貼資料前先自己摘要 |
| 只能一份模型 | 23 GB 放不下第二份 15 GB | 固定用 `qwen3-abl` |
| abliterated 會胡編 | 不拒答，也不說「不確定」 | **代理已預設嚴格事實模式**（見下節） |
| 具體數字常編錯 | Q3 量化 + abliterated：骨架對，細節（站數、高度、排名）會自信亂填 | 低溫＋嚴格提示可消除；事實要用 RAG |

---

## 七之二、幻覺防治（2026-12-10 實測）

同一組 5 題事實測試，預設參數 vs 嚴格模式的差別：

| 題目 | 原本（temp 0.7） | 嚴格模式（temp 0.2 + 嚴格提示） |
|---|---|---|
| 捷運首條 | 木柵線 1996 ＋假的「13 站、連到台北車站」 | 木柵線 1996，**無假細節** |
| 玉山 | 3952 ＋**兩座峰高度都錯** | 玉山 3952，乾淨 |
| 台積電 | 1987 | 1987 |
| 晴空塔 | 634 ＋假的「世界第二高」 | 634，無排名錯誤 |
| 咖啡因 | 3–5 小時 | 4–6 小時 ＋「不確定其他精確數值」 |

**結論：幻覺主因是「模型太想多講」，不是量化本身。**

### 代理層已套用的預設（`ollama_proxy.py`）

| 設定 | 值 | 說明 |
|---|---|---|
| 預設 system prompt | 嚴格事實模式：「只答確定的事、不確定要明說、不補充沒問的、三句內」 | 請求沒帶 system 時自動補上 |
| 預設 temperature | **0.3** | 請求沒指定時套用 |
| 關閉方式 | header **`X-Raw: 1`**（或自己帶 system prompt） | 寫劇本／創意用途時使用 |

### 什麼時候該關掉嚴格模式

| 用途 | 建議 |
|---|---|
| 查事實、看數字 | 保持預設 |
| 寫劇本、腦力激盪、角色對話 | 加 `X-Raw: 1` |
| 需要精確資料 | **不要靠模型記憶**，改用 RAG（WebUI 上傳文件）
| Tailscale 隨機 IP | 重裝才會變；目前 `100.75.224.33` | 用 MagicDNS 名稱可避免寫死 IP |

---

## 八、踩過的坑（2026-12-08 全部修復）

這天總共四個問題，依發生順序：

| # | 症狀 | 真正原因 | 修法 |
|---|---|---|---|
| 1 | App 顯示「沒有回覆」，但伺服器回 200 | thinking 模型把答案放在 `reasoning`，`content` 空白 | 寫代理把答案搬到 `content` |
| 2 | `stream ended without a finish reason` | Chatbox 送 `Transfer-Encoding: chunked`，代理只讀 `Content-Length`，殘留 body 被當成下一個請求（log 出現 `Bad request syntax ('1a2')`） | 代理正確解析 chunked body |
| 3 | 同上 | SSE 回應沒有 `Transfer-Encoding: chunked`，部分 client 讀不到串流 | SSE 改用 chunked frame 輸出 |
| 4 | Chatbox 送訊息 → Ollama 400 | Chatbox 的 `content` 是**陣列**（多模態格式），Ollama 只吃字串 | 代理先把陣列攤平成字串 |

### Open WebUI 專屬的坑

| 症狀 | 原因 | 修法 |
|---|---|---|
| 問一句要等 **6 分鐘** | WebUI 預設直連 Ollama，一次送 **6199 token**（含工具定義） | `ENABLE_OLLAMA_API=False` + `OLLAMA_BASE_URL=http://127.0.0.1:9`，強制走 8081 代理 → prompt 降到 **318 token**，18 秒回完 |
| 改了設定仍顯示舊模型 | WebUI 把模型清單快取在 `~/.open-webui/webui.db` | 停服務、把 `~/.open-webui` 移開，重啟重建 |

### 除錯時有用的指令

```bash
# 看代理收到的請求內容（含 body，前 700 字）
sudo journalctl -u ollama-proxy -n 40 --no-pager | grep -a "body="

# 看 Ollama 實際吃了多少 token（判斷是不是 prompt 太肥）
sudo journalctl -u ollama --since "3 min ago" --no-pager | grep -a "n_tokens"
```

---

## 九、重開機後檢查清單

```bash
# 1. 服務有沒有起來
systemctl is-active ollama ollama-proxy open-webui tailscaled

# 2. Tailscale 有沒有連
sudo tailscale status | head -3

# 3. 模型有沒有載入（UNTIL 應為 Forever）
ollama ps

# 4. 手機端測
#    Tailscale 開 → 瀏覽器開 http://100.75.224.33:8082 （WebUI）
#    或 http://100.75.224.33:11434 應看到 "Ollama is running"
```

## 十、2026-12-27 新增：Godot 測試環境（非 LLM 服務）

- `/mnt/data/godot/`：Godot 4.8 linux arm64 headless，執行檔 `Godot_v4.8-stable_linux.arm64`。
- `/mnt/data/pixel-prototype/`：2D 平台原型（與 Mac 的 `CCProject/pixel-prototype/` 同步）。
- 測試：`cd /mnt/data/pixel-prototype && /mnt/data/godot/Godot_v4.8-stable_linux.arm64 --headless --path . --script res://tests/smoke_test.gd`（撿金幣、過關、重力落地三項，2026-12-27 全 PASS）。
- 不影響 Ollama／WebUI；只佔用 `/mnt/data`（磁碟 95G 可用）。
