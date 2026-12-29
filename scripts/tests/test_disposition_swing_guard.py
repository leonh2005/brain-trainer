# -*- coding: utf-8 -*-
"""準處置 → 隔日沖剔除：targets_from_predict 的篩選規則。"""
import importlib.util
from pathlib import Path

_GUARD = Path(__file__).resolve().parents[1] / 'disposition_swing_guard.py'
_spec = importlib.util.spec_from_file_location('disposition_swing_guard', _GUARD)
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)


def test_targets_from_predict():
    pred = {
        'tonight': [{'code': '5388', 'name': '中磊', 'streak': 3}],
        'danger': [
            {'code': '7823', 'name': '奧義', 'est_hit': True, 'est_pct': 27.5},
            {'code': '2412', 'name': '中華電', 'est_hit': False, 'est_pct': 10.0},
            {'code': '2330', 'name': '台積電'},          # 沒有盤中估 → 不算準處置
        ],
    }
    out = g.targets_from_predict(pred)
    assert set(out) == {'5388', '7823'}
    assert '今晚將被處置' in out['5388']
    assert '27.50%' in out['7823']


def test_targets_empty_when_no_predict():
    assert g.targets_from_predict(None) == {}
    assert g.targets_from_predict({}) == {}
