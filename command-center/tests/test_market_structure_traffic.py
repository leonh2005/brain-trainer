"""盤中結構備援不可在盤後持續消耗 Shioaji 查詢流量。"""
from datetime import date, datetime

import pytest

import sources


def test_gateway_structure_outside_market_hours_does_not_query(monkeypatch):
    calls = []
    monkeypatch.setattr(sources, '_gateway_market_open', lambda: False, raising=False)
    monkeypatch.setattr(sources, '_proxy', lambda *args, **kwargs: calls.append(args) or {})

    assert sources._gateway_structure(date(2026, 12, 28)) is None
    assert calls == []


@pytest.mark.parametrize('now, expected', [
    (datetime(2026, 12, 28, 8, 54), False),
    (datetime(2026, 12, 28, 8, 55), True),
    (datetime(2026, 12, 28, 13, 35), True),
    (datetime(2026, 12, 28, 13, 36), False),
    (datetime(2026, 12, 27, 10, 0), False),   # 週日
    (datetime(2026, 12, 25, 10, 0), False),   # 休市日
])
def test_gateway_market_open_schedule(now, expected):
    assert sources._gateway_market_open(now) is expected
