"""holiday_guard 跨年連假判定回歸測試。

2026-12-29 事故：data/tw_market_holidays.json 只有 2025/2026，
lookahead 跨到 2027 時 2027-01-01 被當交易日 → 連假守衛回「近期無連假」。
"""
from datetime import date

import holiday_guard as hg


def test_missing_holiday_years_flags_next_year_in_december():
    # 2026-12-29 + 25 天會跨到 2027，假日檔只有 2026 → 要回報缺 2027
    assert hg.missing_holiday_years(date(2026, 12, 29), {2026}) == [2027]


def test_missing_holiday_years_empty_when_covered():
    assert hg.missing_holiday_years(date(2026, 12, 29), {2026, 2027}) == []
    # 年中不會碰到明年
    assert hg.missing_holiday_years(date(2026, 6, 1), {2026}) == []


def test_new_year_friday_forms_three_day_weekend():
    """2027-01-01（五）元旦：T-1＝12-31、T-3＝12-29；缺 2027 日曆時會找不到。"""
    hols = {"2027-01-01"}
    assert hg.find_t1(date(2026, 12, 29), hols) == date(2026, 12, 31)
    assert hg.trading_offset(date(2026, 12, 29), date(2026, 12, 31), hols) == 3
    assert hg.next_trading_day(date(2026, 12, 31), hols) == date(2027, 1, 4)
    # 沒把 2027-01-01 列進休市 → 誤判成交易日，找不到連假
    assert hg.find_t1(date(2026, 12, 29), set()) is None
