"""Pure 1-minute-bar rules for the overnight swing exit monitor."""

STOP_PCT = 0.02
OPENING_RANGE_END = '09:05'
TIME_LIMIT = '09:10'


def evaluate_exit(bars: list[dict], baseline: float, now: str) -> dict | None:
    """Return the first exit signal from closed 1-minute bars, or None.

    Each bar has ``t`` (HH:MM), ``low``, ``close`` and ``volume``. Stop loss
    uses the bar low; VWAP uses the existing monitor's close-times-volume
    approximation. ``now`` is the current local HH:MM and enforces the cutoff.
    """
    ordered = sorted(bars, key=lambda bar: bar['t'])
    stop_price = baseline * (1 - STOP_PCT)
    signals = []

    for bar in ordered:
        if bar['low'] <= stop_price:
            signals.append({
                'reason': 'stop_loss',
                'time': bar['t'],
                'price': bar['close'],
                'vwap': None,
                'stop_price': stop_price,
            })
            break

    opening = [bar for bar in ordered if '09:00' <= bar['t'] < OPENING_RANGE_END]
    after_opening = [bar for bar in ordered if bar['t'] >= OPENING_RANGE_END]
    if now >= OPENING_RANGE_END and len(opening) == 5 and after_opening:
        opening_low = min(bar['low'] for bar in opening)
        broken = next((bar for bar in after_opening if bar['low'] < opening_low), None)
        if broken:
            signals.append({
                'reason': 'opening_range_low',
                'time': broken['t'],
                'price': broken['close'],
                'vwap': None,
                'stop_price': stop_price,
            })

    cumulative_volume = 0
    cumulative_pv = 0.0
    below_vwap = []
    latest_vwap = None
    for bar in ordered:
        volume = max(0, int(bar['volume']))
        cumulative_volume += volume
        cumulative_pv += bar['close'] * volume
        vwap = cumulative_pv / cumulative_volume if cumulative_volume else None
        if bar['t'] >= OPENING_RANGE_END and vwap is not None and bar['close'] < vwap:
            below_vwap.append((bar, vwap))
        else:
            below_vwap.clear()
        latest_vwap = vwap
        if len(below_vwap) == 2:
            signal_bar, signal_vwap = below_vwap[-1]
            signals.append({
                'reason': 'vwap_weakness',
                'time': signal_bar['t'],
                'price': signal_bar['close'],
                'vwap': signal_vwap,
                'stop_price': stop_price,
            })
            break

    if signals:
        priority = {'stop_loss': 0, 'opening_range_low': 1, 'vwap_weakness': 2}
        return min(signals, key=lambda signal: (signal['time'], priority[signal['reason']]))

    if now >= TIME_LIMIT:
        last = ordered[-1] if ordered else {}
        return {
            'reason': 'time_limit',
            'time': TIME_LIMIT,
            'price': last.get('close'),
            'vwap': latest_vwap,
            'stop_price': stop_price,
        }
    return None
