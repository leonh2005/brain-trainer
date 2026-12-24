import pytest

from swing_exit_backtest import compare_session


def bars_for_day():
    return [
        {
            't': f'09:{minute:02d}',
            'open': 100.0,
            'low': 99.5,
            'close': 100.0,
            'volume': 100,
        }
        for minute in range(1, 11)
    ]


def test_fixed_0910_and_rules_policy_use_0910_close_when_no_trigger():
    result = compare_session(bars_for_day(), baseline=100.0)

    assert result['fixed_0910'].reason == 'fixed_0910'
    assert result['fixed_0910'].time == '09:10'
    assert result['fixed_0910'].fill_assumption == '09:10 end-labeled bar close'
    assert result['fixed_0910'].price == 100.0
    assert result['rules_plus_0910'].reason == 'time_limit'
    assert result['rules_plus_0910'].time == result['fixed_0910'].time
    assert result['rules_plus_0910'].price == result['fixed_0910'].price


@pytest.mark.parametrize(
    ('open_price', 'low', 'expected_fill'),
    [
        (98.5, 97.9, 98.0),  # intrabar touch fills at the stop
        (97.7, 97.5, 97.7),  # opening gap through stop fills at the open
    ],
)
def test_two_percent_stop_models_intrabar_and_gap_through_fills(
    open_price, low, expected_fill
):
    bars = bars_for_day()
    bars[6].update(open=open_price, low=low, close=98.2)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'stop_loss'
    assert result.time == '09:07'
    assert result.price == pytest.approx(expected_fill)
    assert result.return_pct == pytest.approx((expected_fill / 100 - 1) * 100)


def test_two_percent_stop_is_active_during_opening_range():
    bars = bars_for_day()
    bars[2].update(open=98.5, low=97.9, close=98.2)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'stop_loss'
    assert result.time == '09:03'
    assert result.price == pytest.approx(98.0)


def test_missing_minute_open_uses_explicit_stop_price_assumption():
    bars = bars_for_day()
    bars[6].update(low=97.9, close=98.2)
    bars[6].pop('open')

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'stop_loss'
    assert result.price == pytest.approx(98.0)
    assert result.fill_assumption == 'stop price; gap-through unknown (open missing)'


def test_opening_range_low_break_exits_at_confirming_bar_close():
    bars = bars_for_day()
    bars[0:5] = [
        {**bar, 'low': 99.5}
        for bar in bars[0:5]
    ]
    bars[5].update(low=99.4, close=99.6)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'opening_range_low'
    assert result.time == '09:06'
    assert result.price == pytest.approx(99.6)


def test_two_consecutive_closes_below_running_vwap_exit_on_second_close():
    bars = bars_for_day()
    for bar in bars[:5]:
        bar['low'] = 99.0
    bars[5].update(low=99.1, close=99.5)
    bars[6].update(low=99.1, close=99.5)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'vwap_weakness'
    assert result.time == '09:07'
    assert result.price == pytest.approx(99.5)


def test_one_close_below_vwap_does_not_trigger():
    bars = bars_for_day()
    for bar in bars[:5]:
        bar['low'] = 99.0
    bars[5].update(low=99.1, close=99.5)
    bars[6].update(low=99.1, close=100.5)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'time_limit'
    assert result.time == '09:10'


def test_stop_has_priority_when_multiple_rules_trigger_in_same_bar():
    bars = bars_for_day()
    for bar in bars[:5]:
        bar['low'] = 99.0
    bars[5].update(open=98.5, low=97.8, close=97.8)

    result = compare_session(bars, baseline=100.0)['rules_plus_0910']

    assert result.reason == 'stop_loss'
    assert result.price == pytest.approx(98.0)


@pytest.mark.parametrize(
    ('bars', 'baseline'),
    [
        (bars_for_day()[:-1], 100.0),
        (bars_for_day()[:9] + [bars_for_day()[8]], 100.0),
        (bars_for_day(), 0.0),
    ],
)
def test_rejects_incomplete_or_invalid_session_input(bars, baseline):
    with pytest.raises(ValueError):
        compare_session(bars, baseline)
