# -*- coding: utf-8 -*-
"""處置股預測：用官方注意股清單的累積規則（2026-12-29 以 TWSE 實際資料回測）。

規則（TWSE 4 碼個股，2026-11-01–12-28 實測 31/31 命中、0 誤報）：
- 同一款連續 3 個交易日列為注意股（實測命中時皆為第一款＝6 日累積漲跌幅）→
  當天收盤後公布處置，次一交易日生效（5 分鐘分盤撮合）。
- 已在處置期間的個股不重複計算（排除後才不會誤報）。
- 「最近十個營業日已有六次」條款（37 件中的 4 件）沒有可精準重現的公開欄位，未納入。

盤中預估：
- 對象＝前一日為止「第一款連續 2 日」的個股。
- 用即時價估算今日收盤的 6 日累積漲跌幅：近 5 個交易日漲跌幅加總＋今日漲跌幅，
  |估計| ≥ 25% 視為可望達第一款門檻（今晚成為連續第 3 日 → 明起處置）。
  第一款在百分比之外似有附加條件，估達不等於必中，只當警示用。
"""

import re
from datetime import date, timedelta

KUAN_RE = re.compile(r'第([一二三四五六七八九十]+)款')
SIX_DAY_THRESHOLD = 25.0   # 第一款：6 個營業日累積收盤價漲跌幅門檻（%）
TRIGGER_STREAK = 3         # 同一款連續 N 個交易日 → 處置


def kuan_set(text: str) -> set:
    """注意理由文字 → 款別集合（只回傳國字數字，如 {'一'}、{'十三'}）。"""
    return set(KUAN_RE.findall(text or ''))


def roc_to_iso(s) -> str:
    """民國年日期轉 ISO：'115.12.28' / '115/12/28' / '1151228' → '2026-12-28'。"""
    t = str(s).strip().replace('/', '.').replace('-', '.')
    if '.' in t:
        y, m, d = t.split('.')[:3]
    else:
        t = t.replace(' ', '')
        y, m, d = t[:-4], t[-4:-2], t[-2:]
    return f'{int(y) + 1911}-{int(m):02d}-{int(d):02d}'


def trading_days_back(end_iso: str, n: int, holidays: set) -> list:
    """從 end_iso（含）往回取 n 個交易日（由舊到新）。holidays 為 ISO 日期集合。"""
    d = date.fromisoformat(end_iso)
    out = []
    while len(out) < n:
        if d.weekday() < 5 and d.isoformat() not in holidays:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return list(reversed(out))


def parse_notice_rows(rows, start_iso: str = None, end_iso: str = None) -> list:
    """TWSE 注意股 API 的 data 列 → [{code, name, date, reason, kuans}]。

    API 查區間時會夾帶起日前的資料（實測查 11/01 起含 10/29 兩筆），
    這裡依 start_iso/end_iso 過濾，呼叫端才不會把舊資料算進連續天數。
    """
    out = []
    for r in rows or []:
        try:
            code = str(r[1])
            d = roc_to_iso(r[5])
        except (IndexError, TypeError, ValueError):
            continue
        if start_iso and d < start_iso:
            continue
        if end_iso and d > end_iso:
            continue
        reason = r[4] or ''
        out.append({'code': code, 'name': r[2], 'date': d,
                    'reason': reason, 'kuans': kuan_set(reason)})
    return out


def predict(items: list, disposed_codes: set, holidays: set) -> dict:
    """由注意股清單推算處置候選。

    items: parse_notice_rows 的輸出
    disposed_codes: 目前在處置期間（start <= asof <= end）的代號集合
    回傳 {'asof': 最新注意日, 'tonight': [...], 'danger': [...]}
      tonight = 第一款連續 >= 3 日 → 今晚公布處置、明起分盤
      danger  = 第一款連續 == 2 日 → 明天再達標就處置
    """
    if not items:
        return {'asof': None, 'tonight': [], 'danger': []}
    asof = max(x['date'] for x in items)
    by = {}
    names = {}
    for x in items:
        by.setdefault(x['code'], {}).setdefault(x['date'], set()).update(x['kuans'])
        names[x['code']] = x['name']
    days = trading_days_back(asof, 6, holidays)
    tonight, danger = [], []
    for code, dmap in by.items():
        if code in disposed_codes:
            continue
        streak = 0
        for d in reversed(days):
            if '一' in dmap.get(d, set()):
                streak += 1
            else:
                break
        if streak >= TRIGGER_STREAK:
            tonight.append({'code': code, 'name': names.get(code, ''),
                            'streak': streak, 'date': asof})
        elif streak == 2:
            danger.append({'code': code, 'name': names.get(code, ''),
                           'streak': streak, 'date': asof})
    tonight.sort(key=lambda x: x['code'])
    danger.sort(key=lambda x: x['code'])
    return {'asof': asof, 'tonight': tonight, 'danger': danger}


def six_day_estimate(prior_closes: list, live_price: float) -> float:
    """6 日累積漲跌幅估計（%）：近 5 個已完成交易日漲跌幅加總＋今日至今漲跌幅。

    prior_closes: 到昨日為止的 6 個收盤價（舊→新）
    live_price: 今日現價
    """
    closes = list(prior_closes)
    if len(closes) < 6 or not live_price:
        return 0.0
    total = 0.0
    for i in range(1, 6):
        total += (closes[i] / closes[i - 1] - 1) * 100
    total += (live_price / closes[-1] - 1) * 100
    return round(total, 2)
