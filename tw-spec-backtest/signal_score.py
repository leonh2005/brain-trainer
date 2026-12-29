# -*- coding: utf-8 -*-
"""六策略訊號的「利多／利空」因子與加權總分（2026-12-29 新增）。

原本「分數」是每個策略自己的 0~100 分（SNR raw/65、海龜 80/100、VWAP 60~90…），
跨策略不可比。這裡改成統一的「總分」：每個因子依合理性（證據強度）給權重，
利多加分、利空扣分，總分＝利多權重和 − 利空權重和。

權重依「合理性」高→低：
  利多
  +25  創 60 日新高（突破前高，動能證據最強）
  +20  均線多頭排列（MA20 > MA60 且收盤站上 MA20）
  +20  多策略共振（res_count ≥ 3；=2 給 +10）
  +15  量能放大（成交量 ≥ 20 日均量 ×1.2）
  +15  回踩支撐／突破頸線（SNR 系列 meta.level 的支撐結構）
  +15  風險報酬比 ≥ 3（2~3 給 +10）
  − 利空
  −20  跌破月線（收盤 < MA20）
  −20  乖離月線 ≥ 15%（過熱追高；10~15% 扣 10）
  −10  量縮（成交量 < 20 日均量 ×0.8）
  −10  短期漲多（5 日漲幅 ≥ 15%）
  −10  弱勢 K 棒（收黑 K 或長上影線）
  −10  波動過大（ATR14 / 收盤 ≥ 5%）
  −10  風險報酬比 < 1.5
"""
from __future__ import annotations

LIMIT_BARS = 260   # 最多取最近 260 根日 K


def load_bars(conn, code: str, date: str, limit: int = LIMIT_BARS) -> list:
    """取 code 到 date（含）為止的日 K，舊→新：[(date, o, h, l, c, v), ...]。"""
    rows = conn.execute(
        'SELECT date, open, high, low, close, volume FROM daily_adj '
        'WHERE code = ? AND date <= ? ORDER BY date DESC LIMIT ?',
        (code, date, limit),
    ).fetchall()
    return [tuple(r) for r in reversed(rows)]


def evaluate(bars: list, sig: dict = None, res_count: int = None) -> dict:
    """bars：load_bars 的輸出（舊→新，最後一根＝訊號日）。

    回傳 {'total': 加權總分, 'items': [{'kind': '利多'|'利空', 'label', 'weight'}]}
    """
    items = []
    if not bars:
        return {'total': 0, 'items': items}
    sig = sig or {}

    def add(kind, label, weight):
        items.append({'kind': kind, 'label': label, 'weight': weight})

    last = bars[-1]
    o, h, l, c, v = last[1], last[2], last[3], last[4], last[5] or 0
    closes = [b[4] for b in bars if b[4] is not None]
    vols = [b[5] or 0 for b in bars]
    n = len(closes)

    def _ma(k):
        return sum(closes[-k:]) / k if n >= k else None

    ma20, ma60 = _ma(20), _ma(60)

    # ── 利多 ──────────────────────────────────────────────
    if n >= 2 and c is not None:
        prior_highs = [b[2] for b in bars[-61:-1] if b[2] is not None]
        if prior_highs and c > max(prior_highs):
            add('利多', '創60日新高', 25)
    if ma20 and ma60 and ma20 > ma60 and c > ma20:
        add('利多', '均線多頭排列', 20)
    elif ma20 and c > ma20:
        add('利多', '站上月線', 10)
    if n >= 21:
        v20 = sum(vols[-21:-1]) / 20
        if v20 > 0 and v >= 1.2 * v20:
            add('利多', '量能放大', 15)
    lvl = str((sig.get('meta') or {}).get('level') or '')
    if lvl:
        add('利多', f'支撐結構（{lvl}）', 15)
    targets = sig.get('targets') or []
    entry, stop = sig.get('entry_ref'), sig.get('stop_ref')
    if targets and entry and stop and entry > stop:
        rr = (targets[0] - entry) / (entry - stop)
        if rr >= 3:
            add('利多', f'風險報酬比 {rr:.1f}（≥3）', 15)
        elif rr >= 2:
            add('利多', f'風險報酬比 {rr:.1f}（≥2）', 10)
        elif rr < 1.5:
            add('利空', f'風險報酬比僅 {rr:.1f}', 10)
    rc = res_count if res_count is not None else sig.get('res_count') or 1
    if rc >= 3:
        add('利多', f'{rc} 策略共振', 20)
    elif rc == 2:
        add('利多', '2 策略共振', 10)

    # ── 利空 ──────────────────────────────────────────────
    if ma20 and c is not None:
        if c < ma20:
            add('利空', '跌破月線', 20)
        dev = (c / ma20 - 1) * 100
        if dev >= 15:
            add('利空', f'乖離月線 {dev:.0f}%（過熱）', 20)
        elif dev >= 10:
            add('利空', f'乖離月線 {dev:.0f}%', 10)
    if n >= 21:
        v20 = sum(vols[-21:-1]) / 20
        if v20 > 0 and v < 0.8 * v20:
            add('利空', '量縮', 10)
    if n >= 6 and closes[-6]:
        chg5 = (c / closes[-6] - 1) * 100
        if chg5 >= 15:
            add('利空', f'5日漲幅 +{chg5:.0f}%（短線漲多）', 10)
    if o is not None and c is not None and c < o:
        add('利空', '收黑K', 10)
    if None not in (h, l, o, c) and h > l:
        upper = h - max(o, c)
        lower = min(o, c) - l
        if upper > (h - l) * 0.5 and upper > lower * 2:
            add('利空', '長上影線', 10)
    if n >= 15 and c:
        trs = []
        for i in range(n - 14, n):
            hh, ll, pc = bars[i][2], bars[i][3], bars[i - 1][4]
            trs.append(max(hh - ll, abs(hh - pc), abs(ll - pc)))
        atr = sum(trs) / 14
        if atr / c * 100 >= 5:
            add('利空', f'波動大（ATR {atr / c * 100:.1f}%）', 10)

    total = sum(x['weight'] for x in items if x['kind'] == '利多') \
        - sum(x['weight'] for x in items if x['kind'] == '利空')
    return {'total': round(total, 1), 'items': items}


def icons_html(sig_score: dict, esc) -> str:
    """利多利空圖示（🟢／🔴＋因子名），滑過看權重；詳見頁面底部說明。"""
    d = sig_score or {}
    items = d.get('items') or d.get('score_items') or []
    if not items:
        return '—'
    out = []
    for x in items:
        cls = 'pos' if x['kind'] == '利多' else 'neg'
        mark = '🟢' if x['kind'] == '利多' else '🔴'
        signed = f"+{x['weight']}" if x['kind'] == '利多' else f"\u2212{x['weight']}"
        title = f"{x['kind']} {x['label']}（{signed}）"
        out.append(f'<span class="{cls}" title="{esc(title)}" style="white-space:nowrap;margin-right:6px">'
                   f"{mark}{esc(x['label'])}</span>")
    return ''.join(out)
