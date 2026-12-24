"""Offline comparison of fixed 09:10 and monitor-style swing exits.

Input is exactly the ten end-labeled gateway 1-minute bars from 09:01 through
09:10; the 09:01 bar is the first completed minute after the 09:00 open.
Both policies mark the 09:10 time exit at the 09:10 close. The rule policy
models a 2% stop fill at the stop price (or bar open if gapped through when
available), while opening-range and VWAP signals fill at the confirming close.
If bar open is unavailable, the stop-price fill is an explicit assumption and
gap-through execution cannot be modeled.

This module is deliberately independent of the live monitor and all market
data clients. Synthetic tests validate mechanics only; they are not performance
results. Fees, slippage, partial fills, and price-limit constraints are omitted.
"""

from dataclasses import dataclass
from math import isfinite
from typing import Mapping, Sequence


SESSION_TIMES = tuple(f'09:{minute:02d}' for minute in range(1, 11))
STOP_PCT = 0.02


@dataclass(frozen=True)
class ExitResult:
    policy: str
    reason: str
    time: str
    price: float
    return_pct: float
    fill_assumption: str


def _validated_bars(
    bars: Sequence[Mapping[str, object]], baseline: float
) -> tuple[list[dict[str, float | str | None]], float]:
    try:
        baseline = float(baseline)
    except (TypeError, ValueError):
        raise ValueError('baseline must be a positive finite number') from None
    if not isfinite(baseline) or baseline <= 0:
        raise ValueError('baseline must be a positive finite number')
    if len(bars) != len(SESSION_TIMES):
        raise ValueError('session must contain exactly 09:01 through 09:10')

    normalized = []
    for bar, expected_time in zip(bars, SESSION_TIMES):
        if bar.get('t') != expected_time:
            raise ValueError('bars must contain each session minute from 09:01 in order')
        try:
            raw_open = bar.get('open')
            open_price = float(raw_open) if raw_open is not None else None
            low = float(bar['low'])
            close = float(bar['close'])
            volume = float(bar['volume'])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f'{expected_time} bar has invalid OHLCV values') from None
        prices = [low, close]
        if open_price is not None:
            prices.append(open_price)
        if (
            not all(isfinite(value) for value in (*prices, volume))
            or min(prices) <= 0
            or volume < 0
            or low > close
            or (open_price is not None and low > open_price)
        ):
            raise ValueError(f'{expected_time} bar has invalid OHLCV values')
        normalized.append({
            't': expected_time,
            'open': open_price,
            'low': low,
            'close': close,
            'volume': volume,
        })
    return normalized, baseline


def compare_session(
    bars: Sequence[Mapping[str, object]], baseline: float
) -> dict[str, ExitResult]:
    """Compare time-only exit with stop/opening-range/VWAP plus 09:10 cutoff.

    ``baseline`` is the reference entry/previous-close price used to calculate
    the stop and simple gross return. Returns are percentages, before costs.
    """
    ordered, baseline = _validated_bars(bars, baseline)

    def result(
        policy: str, reason: str, time: str, price: float, fill_assumption: str
    ) -> ExitResult:
        return ExitResult(
            policy=policy,
            reason=reason,
            time=time,
            price=price,
            return_pct=(price / baseline - 1) * 100,
            fill_assumption=fill_assumption,
        )

    fixed_exit = result(
        'fixed_0910',
        'fixed_0910',
        '09:10',
        ordered[-1]['close'],
        '09:10 end-labeled bar close',
    )

    opening_low = min(bar['low'] for bar in ordered[:5])
    stop_price = baseline * (1 - STOP_PCT)
    cumulative_volume = 0.0
    cumulative_pv = 0.0
    below_vwap_count = 0
    rule_exit = None

    for index, bar in enumerate(ordered):
        cumulative_volume += bar['volume']
        cumulative_pv += bar['close'] * bar['volume']
        vwap = cumulative_pv / cumulative_volume if cumulative_volume else None

        if bar['low'] <= stop_price:
            open_price = bar['open']
            fill = (
                open_price
                if open_price is not None and open_price <= stop_price
                else stop_price
            )
            fill_assumption = (
                'bar open if gapped through; otherwise stop price'
                if open_price is not None
                else 'stop price; gap-through unknown (open missing)'
            )
            rule_exit = result(
                'rules_plus_0910', 'stop_loss', bar['t'], fill, fill_assumption
            )
            break
        if index < 5:
            continue
        if bar['low'] < opening_low:
            rule_exit = result(
                'rules_plus_0910',
                'opening_range_low',
                bar['t'],
                bar['close'],
                'confirming bar close',
            )
            break

        if vwap is not None and bar['close'] < vwap:
            below_vwap_count += 1
        else:
            below_vwap_count = 0
        if below_vwap_count >= 2:
            rule_exit = result(
                'rules_plus_0910',
                'vwap_weakness',
                bar['t'],
                bar['close'],
                'confirming bar close',
            )
            break

    if rule_exit is None:
        rule_exit = result(
            'rules_plus_0910',
            'time_limit',
            '09:10',
            ordered[-1]['close'],
            '09:10 end-labeled bar close',
        )

    return {
        'fixed_0910': fixed_exit,
        'rules_plus_0910': rule_exit,
    }
