# TWSE / TPEx 注意股與處置股 API 實測筆記（2026-12-29）

## TWSE 注意股
- `GET https://www.twse.com.tw/rwd/zh/announcement/notice?response=json`
- 回應：`{total, date, data}`；`data` 每列索引（本次實測）：
  - `r[1]` 證券代號（字串，4 碼個股需自行篩 `isdigit() and len == 4`）
  - `r[3]` 累計次數
  - `r[4]` 注意理由全文，款別包在 HTML font 標籤內，格式為「﹝第一款﹞」或半形括號；理由例：「最近六個營業日累積收盤價跌幅達42.27%﹝第一款﹞。」
  - `r[5]` 公告日期，民國年 `115/12/28`
- 盤中（14:2x）查當日：`total` 0、`date` None → 清單收盤後才公布。
- 查區間時實測會回傳早於區間起日的資料：要 2026-11-01 起，實際含 2026-10-29 兩筆（2466、4526）；原本算 39 件，按日期過濾後 37 件。
- `https://www.twse.com.tw/zh/announcement/notice.html` 只有查詢介面，沒有注意／處置條件原文。
- WebSearch 對這些法規查詢實測回空（searchCount 0），別依賴。

## TWSE 處置公告（回測用）
- 本回合是先抓到 `/tmp/punish_novdec.json`（`{data: [...]}`），欄位：`r[1]` 公布日期（`115/12/28`）、`r[2]` 代號、`r[5]` 處置條件（`連續三次`、`連續三次及當日沖銷標準`、`最近十個營業日已有六次`），另有處置起訖與理由全文。
- 端點 URL 未留在本回合紀錄；要接進程式前先沿 command-center 現有處置股資料來源（或 TWSE 處置公告 API）確認。

## TPEx（上櫃）
- Swagger：`GET https://www.tpex.org.tw/openapi/swagger.json`（225 paths）
- 相關資料集：
  - `GET https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information`（注意股）
  - `GET https://www.tpex.org.tw/openapi/v1/tpex_disposal_information`（處置股）
  - 另有 `tpex_trading_warning_note`、`tpex_esb_warning_information`、`tpex_esb_disposal_information`
- 注意股欄位：`Date`（`1151228`，無斜線）、`SecuritiesCompanyCode`、`CompanyName`、`TradingInformation`（款別半形如 `(第三款)`）、`ClosePrice`、`PriceEarningRatio`
- 處置股欄位：`Date`、`SecuritiesCompanyCode`、`CompanyName`、`DispositionPeriod`（`1151229~1160105`）、`DispositionReasons`（`連續3個營業日`）、`DisposalCondition`（全文，含「處置原因：連續3個營業日達本中心『公布注意交易資訊』標準，且最近30個營業日內曾發布處置。」）
- 上櫃與上市規則／清單分開，需各自抓取。

## 回測結果（TWSE 4 碼個股，公布日 2026-11-01 至 2026-12-28）
- 處置公告 37 件；條件分類：連續三次 31、連續三次及當日沖銷標準 4、最近十個營業日已有六次 4。
- 規則候選＝「連續 3 個交易日同為第一款」：TP 33、FP 19、FN 4。
  - 4 件 FN 全是「最近十個營業日已有六次」類（2455、6213、6225、9103）。
  - 19 件 FP 全部是「已在處置期間」，期間內不重複公告。
- 加上 10 日 6 次條款並排除處置期間後：37/37 命中、0 漏、0 誤報。
- 「同款」證據：6456 於 11/19 是第13款、11/20–11/23 第一款，11/23 未處置，11/24（第一款連續第 3 日）才處置。
- 生效日＝公布日次一交易日（公布 115/12/28 → 起 115/12/29）；處置期間 5～7 個營業日不等，第二次處置期間更長。

## 解析範例（本次踩過的兩個 bug）
- 款別抽取：`set(re.findall(r'第([一二三四五六七八九十]+)款', txt))` 回傳 `{'一'}`；比對要寫 `'一' in kuan_set(txt)`，寫成 `'第一款' in ...` 會永遠 False，整輪 TP 0 / FP 0 / FN 37。
- 資料結構方向：`pun` 是 code → 日期集合，卻寫成 `pun.get(D, set())`（用日期查）必得空集合；要先反轉成 date → code 集合。
- 交易日計算扣假日：`data/tw_market_holidays.json` 結構為 `{年: {"days": [日期字串]}}`，跨年時把各年 days 聯集。
