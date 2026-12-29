# -*- coding: utf-8 -*-
"""bt0050：0050 回測引擎（讀 backtest-0050/0050.db）。"""
import pytest

import bt0050


def test_snapshot_shape():
    s = bt0050.snapshot()
    assert s['date'] >= '2026-01-01'
    assert s['close'] > 0 and s['rows'] > 5000
    assert s['first_date'] == '2003-06-30'


def test_buyhold_full_range():
    r = bt0050.run_backtest('buyhold')
    assert r['ok'] and r['params']['start'] == '2003-06-30'
    assert len(r['curve']['dates']) == r['db']['rows']
    m = r['metrics']
    assert m['total_return_pct'] > 0 and m['max_drawdown_pct'] < 0
    assert m['final_equity'] == r['curve']['equity'][-1]


def test_dca_invested_matches_months():
    r = bt0050.run_backtest('dca', monthly=5000)
    m = r['metrics']
    assert m['invested'] == m['months'] * 5000
    assert r['params']['monthly'] == 5000


def test_ma_strategy_trades_and_exposure():
    r = bt0050.run_backtest('ma', ma=20, start='2020-01-01', end='2024-12-31')
    m = r['metrics']
    assert m['trades'] > 0 and r['trades']
    assert 0 < m['exposure_pct'] <= 100
    assert len(r['curve']['dates']) < 1300   # 只算指定期間


def test_invalid_inputs():
    with pytest.raises(ValueError):
        bt0050.run_backtest('nope')
    with pytest.raises(ValueError):
        bt0050.run_backtest('buyhold', start='2025-01-01', end='2020-01-01')
