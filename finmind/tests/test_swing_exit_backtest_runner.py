from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from swing_exit_backtest_runner import (
    CACHE_PATH,
    extract_session_bars,
    get_cached_response,
    load_candidate_pairs,
    next_trading_day,
    require_after_close,
    run_pairs,
    summarize,
)


TAIPEI = ZoneInfo('Asia/Taipei')


def test_next_trading_day_skips_weekend_and_calendar_holiday():
    holidays = {'2026': {'days': ['2026-12-25']}}

    assert next_trading_day('2026-12-24', holidays) == '2026-12-28'


def test_next_trading_day_uses_calendar_for_new_year_boundary():
    holidays = {
        '2026': {'days': ['2027-01-01']},
        '2027': {'days': ['2027-01-01']},
    }

    assert next_trading_day('2026-12-31', holidays) == '2027-01-04'


def test_next_trading_day_fails_closed_when_year_calendar_is_missing():
    with pytest.raises(ValueError, match='calendar missing'):
        next_trading_day('2026-12-31', {'2026': {'days': []}})


def test_candidate_pairs_exclude_unfinished_future_sessions():
    track = {
        '2026-12-21': {
            'candidates': [{'code': '7767', 'name': 'old', 'close': 96.5, 'passed': True}]
        },
        '2026-12-24': {
            'candidates': [{'code': '5388', 'name': 'future', 'close': 100, 'passed': True}]
        },
    }
    calendar = {'2026': {'days': ['2026-12-25']}}

    pairs = load_candidate_pairs(track, calendar, as_of='2026-12-24')

    assert [(p['code'], p['session_date']) for p in pairs] == [('7767', '2026-12-22')]


def test_close_gate_blocks_before_1335_and_allows_after():
    with pytest.raises(RuntimeError, match='13:35'):
        require_after_close(datetime(2026, 12, 24, 13, 34, tzinfo=TAIPEI))

    require_after_close(datetime(2026, 12, 24, 13, 35, tzinfo=TAIPEI))


def test_cache_fetches_once_then_reuses_success():
    cache = {}
    saves = []
    calls = []

    def fetcher(code, session_date):
        calls.append((code, session_date))
        return {'ok': True, 'points': [{'t': '09:01', 'price': 100}]}

    def save(updated):
        saves.append(dict(updated))

    first, first_cached = get_cached_response(
        '2330', '2026-12-28', cache, fetcher, save
    )
    second, second_cached = get_cached_response(
        '2330', '2026-12-28', cache, fetcher, save
    )

    assert first == second
    assert first_cached is False
    assert second_cached is True
    assert calls == [('2330', '2026-12-28')]
    assert len(saves) == 1
    assert CACHE_PATH.parent.name == 'data'
    assert CACHE_PATH.parent.parent.name == 'telebot'


def test_cache_retries_prior_failed_entry():
    cache = {'2330|2026-12-28': {'ok': False, 'error': 'timeout'}}
    calls = []

    response, was_cached = get_cached_response(
        '2330',
        '2026-12-28',
        cache,
        lambda code, d: calls.append((code, d)) or {'ok': True, 'points': []},
        lambda updated: None,
    )

    assert response == {'ok': True, 'points': []}
    assert was_cached is False
    assert calls == [('2330', '2026-12-28')]


def test_extract_session_bars_reports_missing_minutes_and_keeps_open_unknown():
    points = [
        {'t': f'09:{minute:02d}', 'price': 100, 'low': 99, 'volume': 10}
        for minute in range(1, 11)
        if minute != 7
    ]

    bars, missing, error = extract_session_bars(points)

    assert bars is None
    assert missing == ['09:07']
    assert error is None

    points.append({'t': '09:07', 'price': 100, 'low': 99, 'volume': 10})
    bars, missing, error = extract_session_bars(points)

    assert missing == []
    assert error is None
    assert bars[0]['open'] is None
    assert bars[0]['close'] == 100


def test_extract_session_bars_rejects_duplicate_minute():
    points = [
        {'t': f'09:{minute:02d}', 'price': 100, 'low': 99, 'volume': 10}
        for minute in range(1, 11)
    ]
    points.append(dict(points[0]))

    bars, missing, error = extract_session_bars(points)

    assert bars is None
    assert missing == []
    assert 'duplicate' in error


def test_runner_skips_and_reports_missing_minutes_without_calling_real_gateway():
    pair = {
        'source_date': '2026-12-21',
        'session_date': '2026-12-22',
        'code': '2330',
        'name': 'synthetic',
        'baseline': 100.0,
    }
    points = [
        {'t': f'09:{minute:02d}', 'price': 100, 'low': 99.5, 'volume': 10}
        for minute in range(1, 11)
        if minute != 4
    ]
    cache = {}

    report = run_pairs(
        [pair],
        cache,
        lambda value: None,
        fetcher=lambda code, session_date: {'ok': True, 'points': points},
        progress=lambda message: None,
        sleep_fn=lambda seconds: None,
    )

    assert report['summary']['pairs_completed'] == 0
    assert report['summary']['pairs_skipped'] == 1
    assert report['skipped'][0]['reason'] == 'missing minute bars'
    assert report['skipped'][0]['missing_minutes'] == ['09:04']
    assert report['summary']['requests_made'] == 1


def test_runner_uses_gateway_shape_with_unavailable_open_and_reports_assumption():
    pair = {
        'source_date': '2026-12-21',
        'session_date': '2026-12-22',
        'code': '2330',
        'name': 'synthetic',
        'baseline': 100.0,
    }
    points = []
    for minute in range(1, 11):
        points.append({
            't': f'09:{minute:02d}',
            'price': 100.0,
            'low': 99.0 if minute < 5 else 99.1,
            'volume': 100,
        })
    points[6].update(price=98.2, low=97.9)
    cache = {}

    report = run_pairs(
        [pair],
        cache,
        lambda value: None,
        fetcher=lambda code, session_date: {'ok': True, 'points': points},
        progress=lambda message: None,
        sleep_fn=lambda seconds: None,
    )

    assert report['summary']['pairs_completed'] == 1
    result = report['results'][0]['exits']['rules_plus_0910']
    assert result['reason'] == 'stop_loss'
    assert result['fill_assumption'] == (
        'stop price; gap-through unknown (open missing)'
    )
    assert report['summary']['net_estimate'] is None


def test_summary_aggregates_gross_only_and_counts_skips():
    rows = [
        {
            'exits': {
                'fixed_0910': {'return_pct': 1.0},
                'rules_plus_0910': {'return_pct': -2.0},
            }
        },
        {
            'exits': {
                'fixed_0910': {'return_pct': -1.0},
                'rules_plus_0910': {'return_pct': 2.0},
            }
        },
    ]

    report = summarize(rows, skipped=[{'reason': 'missing_minutes'}], total_pairs=3)

    assert report['pairs_total'] == 3
    assert report['pairs_completed'] == 2
    assert report['pairs_skipped'] == 1
    assert report['gross']['fixed_0910']['mean_return_pct'] == pytest.approx(0)
    assert report['gross']['fixed_0910']['median_return_pct'] == pytest.approx(0)
    assert report['gross']['rules_plus_0910']['mean_return_pct'] == pytest.approx(0)
    assert report['net_estimate'] is None
    assert report['slippage_assumption'] is None
