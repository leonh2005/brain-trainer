"""test_volume_stats_session: 量能外推的時段守衛。

對應 2026-12-02 事故：盤前 Shioaji total_amount 仍是上一交易日全日累計，
被當成「今日開盤 1 分鐘的累計量」外推 270 倍，卡片顯示量增 +27990%。
"""

from datetime import datetime

import app


def _run(monkeypatch, when, amount=1e12):
    monkeypatch.setattr(app, "_recent_closed_days_avg", lambda n=5: 1000.0)
    monkeypatch.setattr(app, "_volume_profile", lambda: None)
    monkeypatch.setattr(app, "_volume_cache", {"data": None, "ts": 0})
    return app._fetch_volume_stats(today_amount=amount, force=True, now_dt=when)


def test_before_open_refuses_estimate(monkeypatch):
    r = _run(monkeypatch, datetime(2026, 12, 2, 8, 50))
    assert r["est_full_day_100m"] is None
    assert "開盤前" in r["error"]


def test_weekend_refuses_estimate(monkeypatch):
    r = _run(monkeypatch, datetime(2026, 12, 5, 10, 0))  # 週六
    assert r["est_full_day_100m"] is None
    assert "休市" in r["error"]


def test_holiday_refuses_estimate(monkeypatch):
    r = _run(monkeypatch, datetime(2026, 2, 12, 10, 0))  # 春節休市
    assert r["est_full_day_100m"] is None
    assert "休市" in r["error"]


def test_intraday_extrapolates_by_elapsed_time(monkeypatch):
    r = _run(monkeypatch, datetime(2026, 12, 2, 10, 0), amount=300e8)  # 300 億，已過 60/270 分鐘
    assert r["is_estimate"] is True
    assert r["est_full_day_100m"] == 1350.0
    assert r["vol_ratio"] == 1.35


def test_intraday_uses_historical_profile_when_available(monkeypatch):
    """有歷史分布時用它當分母：第 3 分鐘累計比例 5% → 300 億 / 0.05 = 6000 億。"""
    monkeypatch.setattr(app, "_recent_closed_days_avg", lambda n=5: 1000.0)
    monkeypatch.setattr(app, "_volume_profile", lambda: [0.02, 0.035, 0.05] + [0.5] * 267)
    monkeypatch.setattr(app, "_volume_cache", {"data": None, "ts": 0})
    r = app._fetch_volume_stats(today_amount=300e8, force=True, now_dt=datetime(2026, 12, 2, 9, 3))
    assert r["est_full_day_100m"] == 6000.0
    assert r["vol_ratio"] == 6.0
    assert r["label_ready"] is False  # 開盤 30 分鐘內不下四象限結論


def test_after_close_uses_actual_total(monkeypatch):
    r = _run(monkeypatch, datetime(2026, 12, 2, 14, 0), amount=1e12)
    assert r["is_estimate"] is False
    assert r["est_full_day_100m"] == 10000.0
    assert r["as_of"] == "收盤"
