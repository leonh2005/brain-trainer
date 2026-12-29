# -*- coding: utf-8 -*-
"""5850 個股卡片「總分」：原利多指標＋六策略通過 − 利空，依合理性加權。

每個項目各自加權後加總（可為負），細項與個別分數會顯示在卡片上。

權重（依合理性高→低）：
  利多
  +20  六策略：策略共振 W=3 通過（多策略共振，最嚴格）
  +15  六策略：完整海龜通過（3 年回測最佳動能策略）、波段策略「52 週新高」
  +10  六策略：SNR-A／金亨俊／SNR-B 通過、波段策略「突破 20 日高」「新高後陰線」
  +10  法人 10 日買超（天數越長越可信）
  +8   法人 7 日買超
  +5   法人 3 日買超
  +5   六策略：VWAP 通過（勝率尚可、平均 R 為負，權重最低）、多頭 K 線/均線型態（每個）
  利空
  −15  乖離月線 ≥ 15%（過熱追高）
  −10  法人 10 日賣超、跌破月線
  −8   法人 7 日賣超、乖離月線 10~15%
  −5   法人 3 日賣超、空頭 K 線/均線型態（每個）、量縮（< 0.8 × 20 日均量）
"""

BULL_PATTERNS = {'槌子線', '多頭吞噬', '三陽開泰', '黃金交叉', '多頭排列', '四海遊龍'}
BEAR_PATTERNS = {'空頭吞噬', '烏雲罩頂', '死亡交叉', '空頭排列'}

SCREENER_POINTS = {'52週新高': 15, '突破20日高': 10, '新高後陰線': 10}

SPEC_POINTS = {
    'RESONANCE_W3': 20,
    'TURTLE': 15,
    'SNR': 10,
    'JINHYUNG': 10,
    'SNR_B': 10,
    'VWAP': 5,
}
SPEC_LABELS = {
    'SNR': 'SNR-A', 'JINHYUNG': '金亨俊', 'TURTLE': '海龜',
    'RESONANCE_W3': '共振W3', 'VWAP': 'VWAP', 'SNR_B': 'SNR-B',
}
INST_POINTS = [('法人3日', 'inst_3d', 5), ('法人7日', 'inst_7d', 8), ('法人10日', 'inst_10d', 10)]


def evaluate(patterns=None, strategies=None, spec_books=None,
             inst_3d=None, inst_7d=None, inst_10d=None,
             close=None, ma20=None, volume=None, vol20=None) -> dict:
    """回傳 {'total': int, 'items': [{'kind': '利多'|'利空', 'label', 'points'}]}，points 有正負。"""
    items = []

    def add(kind, label, points):
        items.append({'kind': kind, 'label': label, 'points': points})

    for p in patterns or []:
        if p in BULL_PATTERNS:
            add('利多', p, 5)
        elif p in BEAR_PATTERNS:
            add('利空', p, -5)

    for st in strategies or []:
        if st in SCREENER_POINTS:
            add('利多', st, SCREENER_POINTS[st])

    for book in spec_books or []:
        if book in SPEC_POINTS:
            add('利多', f"六策略·{SPEC_LABELS.get(book, book)}", SPEC_POINTS[book])

    inst = {'inst_3d': inst_3d, 'inst_7d': inst_7d, 'inst_10d': inst_10d}
    for label, key, pts in INST_POINTS:
        val = inst.get(key)
        if val is None:
            continue
        if val > 0:
            add('利多', f'{label}買超', pts)
        elif val < 0:
            add('利空', f'{label}賣超', -pts)

    if close is not None and ma20:
        if close < ma20:
            add('利空', '跌破月線', -10)
        else:
            dev = (close / ma20 - 1) * 100
            if dev >= 15:
                add('利空', f'乖離月線 {dev:.0f}%（過熱）', -15)
            elif dev >= 10:
                add('利空', f'乖離月線 {dev:.0f}%', -8)

    if volume is not None and vol20 and volume < 0.8 * vol20:
        add('利空', '量縮', -5)

    total = sum(x['points'] for x in items)
    return {'total': total, 'items': items}
