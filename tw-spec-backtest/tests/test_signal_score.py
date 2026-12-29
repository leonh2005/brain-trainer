# -*- coding: utf-8 -*-
"""signal_score：利多／利空因子與加權總分。"""
import signal_score


def _bars(closes, vols=None):
    """收盤序列 → [(date, o, h, l, c, v)]，簡單起見 o=h=l=c、量固定。"""
    vols = vols or [1000] * len(closes)
    return [(f'2026-01-{i + 1:02d}', c, c, c, c, v)
            for i, (c, v) in enumerate(zip(closes, vols))]


def _labels(sc, kind=None):
    return [x['label'] for x in sc['items'] if kind is None or x['kind'] == kind]


def test_strong_breakout_gets_bullish_items():
    # 60 根 100 元盤整，最後一根跳 130 元、量 3 倍 → 創新高＋多頭排列（MA20>MA60? 平盤時相等 → 不算）
    bars = _bars([100.0] * 60 + [130.0], vols=[1000] * 60 + [3000])
    sc = signal_score.evaluate(bars)
    assert '創60日新高' in _labels(sc)
    assert '量能放大' in _labels(sc)
    assert sc['total'] > 0


def test_weak_below_ma20_deducts():
    bars = _bars([100.0] * 60 + [80.0])
    sc = signal_score.evaluate(bars)
    assert '跌破月線' in _labels(sc, '利空')
    assert sc['total'] < 0


def test_resonance_and_risk_reward_weights():
    bars = _bars([100.0] * 60 + [101.0])
    sig = {'entry_ref': 101.0, 'stop_ref': 100.0, 'targets': [104.0]}   # RR = 3.0
    sc = signal_score.evaluate(bars, sig, res_count=3)
    assert '3 策略共振' in _labels(sc)
    assert any('風險報酬比' in x for x in _labels(sc))
    # 共振 +20、RR +15 都在
    weights = {x['label']: x['weight'] for x in sc['items']}
    assert weights.get('3 策略共振') == 20
    assert any(k.startswith('風險報酬比') and v == 15 for k, v in weights.items())


def test_total_is_long_minus_short():
    bars = _bars([100.0] * 60 + [130.0], vols=[1000] * 60 + [3000])
    sc = signal_score.evaluate(bars)
    long_sum = sum(x['weight'] for x in sc['items'] if x['kind'] == '利多')
    short_sum = sum(x['weight'] for x in sc['items'] if x['kind'] == '利空')
    assert sc['total'] == long_sum - short_sum


def test_icons_html_marks_bull_and_bear():
    sc = {'items': [{'kind': '利多', 'label': '創60日新高', 'weight': 25},
                    {'kind': '利空', 'label': '跌破月線', 'weight': 10}]}
    out = signal_score.icons_html(sc, str)
    assert '🟢創60日新高' in out and '🔴跌破月線' in out
    assert signal_score.icons_html({}, str) == '—'
