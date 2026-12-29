# -*- coding: utf-8 -*-
"""spec_scores：5850 卡片顯示六策略加權總分（讀 live_state.json）。"""
import json

import app as app_module


def test_spec_scores_reads_live_state(tmp_path, monkeypatch):
    p = tmp_path / 'live_state.json'
    p.write_text(json.dumps({'books': {
        'SNR': {'today_signals': [
            {'code': '2330', 'total_score': 40,
             'score_items': [{'kind': '利多', 'label': '量能放大', 'weight': 15}]},
        ]},
        'TURTLE_ORIG': {'today_signals': [{'code': '9999', 'total_score': 1, 'score_items': []}]},
    }}), encoding='utf-8')
    monkeypatch.setattr(app_module, 'SPEC_LIVE_STATE', str(p))
    monkeypatch.setitem(app_module._SPEC_CACHE, 'key', None)
    out = app_module._spec_scores()
    assert out['2330'][0]['total'] == 40
    assert out['2330'][0]['label'] == 'SNR-A'
    assert '9999' not in out          # 對照組 TURTLE_ORIG 不列入


def test_spec_scores_missing_file_returns_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, 'SPEC_LIVE_STATE', str(tmp_path / 'missing.json'))
    monkeypatch.setitem(app_module._SPEC_CACHE, 'key', None)
    assert app_module._spec_scores() == {}
