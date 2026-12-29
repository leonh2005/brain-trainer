# -*- coding: utf-8 -*-
"""disposition_predict：注意股累積規則 → 處置預測的回歸測試。

2026-12-29 事故：規則錯把「連續 3 日」當成任何款混算，會多算一堆誤報；
同款（第一款）連續才算，已在處置期間者排除。
"""
import disposition_predict as dp

HOL = {"2026-12-25"}   # 行憲紀念日週五休市（2026 行事曆）


def _row(code, name, date_roc, reason):
    """模擬 TWSE 注意股 API 的 data 列： [編號, 代號, 名稱, 次數, 理由, 日期, ...]。"""
    return [0, code, name, 1, reason, date_roc, 100.0, '-']


def test_kuan_set_parses_chinese_numerals():
    assert dp.kuan_set('最近六個營業日累積收盤價漲幅達36.89%﹝第一款﹞。') == {'一'}
    assert '十三' in dp.kuan_set('當日沖銷成交量占...比率 65%﹝第十三款﹞。')
    assert dp.kuan_set('') == set()


def test_roc_date_formats():
    assert dp.roc_to_iso('115.12.28') == '2026-12-28'
    assert dp.roc_to_iso('115/12/28') == '2026-12-28'
    assert dp.roc_to_iso('1151228') == '2026-12-28'


def test_trading_days_back_skips_weekend_and_holidays():
    # 12/25 行憲紀念日休市：12/28 往回 3 個交易日 = 12/23, 12/24, 12/28
    days = dp.trading_days_back('2026-12-28', 3, {'2026-12-25'})
    assert days == ['2026-12-23', '2026-12-24', '2026-12-28']


def test_parse_notice_rows_filters_out_of_range():
    rows = [
        _row('2412', '中華電', '115.12.28', '漲幅達30%﹝第一款﹞。'),
        _row('2412', '中華電', '115.10.29', '漲幅達30%﹝第一款﹞。'),
    ]
    items = dp.parse_notice_rows(rows, start_iso='2026-11-15', end_iso='2026-12-29')
    assert [x['date'] for x in items] == ['2026-12-28']
    assert items[0]['kuans'] == {'一'}


def test_three_consecutive_kuan1_means_tonight():
    rows = [
        _row('2412', '中華電', '115.12.23', '漲幅達30%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.24', '漲幅達32%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.28', '漲幅達35%﹝第一款﹞。'),
    ]
    out = dp.predict(dp.parse_notice_rows(rows), set(), HOL)
    assert [x['code'] for x in out['tonight']] == ['2412']
    assert out['tonight'][0]['streak'] == 3
    assert out['danger'] == []


def test_two_consecutive_is_danger():
    rows = [
        _row('2412', '中華電', '115.12.24', '漲幅達32%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.28', '漲幅達35%﹝第一款﹞。'),
    ]
    out = dp.predict(dp.parse_notice_rows(rows), set(), HOL)
    assert out['tonight'] == []
    assert [x['code'] for x in out['danger']] == ['2412']


def test_different_kuan_does_not_count_same_streak():
    # 12/23 是第三款、12/24 與 12/28 才第一款 → 第一款只連續 2 日（danger）
    rows = [
        _row('2412', '中華電', '115.12.23', '成交量放大﹝第三款﹞。'),
        _row('2412', '中華電', '115.12.24', '漲幅達32%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.28', '漲幅達35%﹝第一款﹞。'),
    ]
    out = dp.predict(dp.parse_notice_rows(rows), set(), HOL)
    assert out['tonight'] == []
    assert [x['code'] for x in out['danger']] == ['2412']


def test_already_disposed_is_excluded():
    rows = [
        _row('2412', '中華電', '115.12.23', '漲幅達30%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.24', '漲幅達32%﹝第一款﹞。'),
        _row('2412', '中華電', '115.12.28', '漲幅達35%﹝第一款﹞。'),
    ]
    out = dp.predict(dp.parse_notice_rows(rows), {'2412'}, HOL)
    assert out['tonight'] == [] and out['danger'] == []


def test_six_day_estimate_sums_five_returns_plus_today():
    closes = [100.0, 110.0, 121.0, 133.1, 146.41, 161.051]   # 連 5 日 +10%
    assert dp.six_day_estimate(closes, 177.1561) == 60.0      # 今日再 +10%
    assert dp.six_day_estimate(closes[:5], 100.0) == 0.0      # 少於 6 個收盤價 → 0
