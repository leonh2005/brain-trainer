import pytest

from swing_exit import evaluate_exit


def bar(t, low, close, volume=100):
    return {'t': t, 'low': low, 'close': close, 'volume': volume}


def opening_bars(low=99.0):
    return [bar(f'09:0{i}', low, 100.0) for i in range(5)]


def test_hard_stop_triggers_on_intraminute_low():
    bars = opening_bars()
    bars.append(bar('09:05', 97.9, 99.0))

    signal = evaluate_exit(bars, baseline=100.0, now='09:06')

    assert signal['reason'] == 'stop_loss'
    assert signal['time'] == '09:05'
    assert signal['stop_price'] == pytest.approx(98.0)


def test_opening_range_break_only_after_first_five_minutes():
    bars = opening_bars(low=99.0)
    bars.append(bar('09:05', 98.9, 99.5))

    signal = evaluate_exit(bars, baseline=100.0, now='09:06')

    assert signal['reason'] == 'opening_range_low'


def test_opening_range_does_not_trigger_within_its_own_five_bars():
    bars = [bar(f'09:0{i}', 99.0 - i * 0.1, 100.0) for i in range(5)]

    assert evaluate_exit(bars, baseline=100.0, now='09:05') is None


def test_two_consecutive_closes_below_vwap_trigger():
    bars = [bar(f'09:0{i}', 108.0, 110.0) for i in range(5)]
    bars.extend([bar('09:05', 108.1, 109.0), bar('09:06', 108.1, 109.0)])

    signal = evaluate_exit(bars, baseline=110.0, now='09:07')

    assert signal['reason'] == 'vwap_weakness'
    assert signal['time'] == '09:06'
    assert signal['vwap'] > 109.0


def test_one_close_below_vwap_is_not_enough():
    bars = [bar(f'09:0{i}', 108.0, 110.0) for i in range(5)]
    bars.extend([bar('09:05', 108.1, 109.0), bar('09:06', 108.1, 111.0)])

    assert evaluate_exit(bars, baseline=110.0, now='09:07') is None


def test_returns_earliest_signal_when_multiple_conditions_are_met():
    bars = [bar(f'09:0{i}', 108.0, 110.0) for i in range(5)]
    bars.extend([
        bar('09:05', 108.1, 109.0),
        bar('09:06', 108.1, 109.0),
        bar('09:07', 107.0, 108.0),
    ])

    signal = evaluate_exit(bars, baseline=110.0, now='09:08')

    assert signal['reason'] == 'vwap_weakness'
    assert signal['time'] == '09:06'


def test_nine_ten_is_forced_exit_if_no_signal():
    bars = opening_bars(low=99.0)

    signal = evaluate_exit(bars, baseline=100.0, now='09:10')

    assert signal['reason'] == 'time_limit'
    assert signal['time'] == '09:10'


def test_time_limit_still_triggers_when_no_minute_bars_are_available():
    signal = evaluate_exit([], baseline=100.0, now='09:10')

    assert signal['reason'] == 'time_limit'
    assert signal['price'] is None
