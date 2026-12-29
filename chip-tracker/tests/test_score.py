# -*- coding: utf-8 -*-
"""score.evaluate：5850 個股總分＝原利多指標＋六策略通過 − 利空（加權）。"""
import json

import app as app_module
import score


def _by_label(res):
    return {x['label']: x['points'] for x in res['items']}


def test_bull_patterns_strategies_and_spec_books():
    res = score.evaluate(patterns=['多頭吞噬'], strategies=['52週新高'],
                         spec_books=['TURTLE', 'RESONANCE_W3'])
    d = _by_label(res)
    assert d['多頭吞噬'] == 5
    assert d['52週新高'] == 15
    assert d['六策略·海龜'] == 15
    assert d['六策略·共振W3'] == 20
    assert res['total'] == 55


def test_bear_patterns_and_inst_sell():
    res = score.evaluate(patterns=['空頭吞噬', '死亡交叉'], inst_3d=-100, inst_7d=500, inst_10d=None)
    d = _by_label(res)
    assert d['空頭吞噬'] == -5 and d['死亡交叉'] == -5
    assert d['法人3日賣超'] == -5
    assert d['法人7日買超'] == 8
    assert '法人10日買超' not in d and '法人10日賣超' not in d
    assert res['total'] == -5 - 5 - 5 + 8


def test_ma20_deviation_and_volume_shrink():
    below = score.evaluate(close=90, ma20=100)
    assert _by_label(below)['跌破月線'] == -10
    hot = score.evaluate(close=120, ma20=100)
    assert any(lbl.startswith('乖離月線') and pts == -15 for lbl, pts in _by_label(hot).items())
    warm = score.evaluate(close=112, ma20=100)
    assert any(lbl.startswith('乖離月線') and pts == -8 for lbl, pts in _by_label(warm).items())
    shrink = score.evaluate(volume=50, vol20=100)
    assert _by_label(shrink)['量縮'] == -5


def test_total_is_sum_of_points():
    res = score.evaluate(patterns=['多頭吞噬', '空頭吞噬'], strategies=['突破20日高'],
                         spec_books=['VWAP'], inst_3d=1, close=101, ma20=100)
    assert res['total'] == sum(x['points'] for x in res['items'])


def test_spec_passes_reads_live_state(tmp_path, monkeypatch):
    p = tmp_path / 'live_state.json'
    p.write_text(json.dumps({'books': {
        'SNR': {'today_signals': [{'code': '2330'}]},
        'TURTLE': {'today_signals': [{'code': '2330'}, {'code': '2317'}]},
        'TURTLE_ORIG': {'today_signals': [{'code': '9999'}]},
    }}), encoding='utf-8')
    monkeypatch.setattr(app_module, 'SPEC_LIVE_STATE', str(p))
    monkeypatch.setitem(app_module._SPEC_CACHE, 'key', None)
    out = app_module._spec_passes()
    assert out['2330'] == ['SNR', 'TURTLE']
    assert out['2317'] == ['TURTLE']
    assert '9999' not in out          # 對照組 TURTLE_ORIG 不列


def test_spec_passes_missing_file_returns_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, 'SPEC_LIVE_STATE', str(tmp_path / 'missing.json'))
    monkeypatch.setitem(app_module._SPEC_CACHE, 'key', None)
    assert app_module._spec_passes() == {}
