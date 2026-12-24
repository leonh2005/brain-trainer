#!/usr/bin/env python3
"""After-close historical runner for the overnight swing exit comparison.

This script is intentionally not imported by the live monitor. It reads the
tracked swing history, calls only the local gateway's sequential /intraday
endpoint, and writes its resumable response cache and report under telebot/data.
"""

import json
import os
import statistics
import sys
import time
from dataclasses import asdict
from datetime import date, datetime, time as wall_time, timedelta
from math import isfinite
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from swing_exit_backtest import SESSION_TIMES, compare_session


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / 'telebot' / 'data'
SWING_TRACK_PATH = DATA_DIR / 'swing_track.json'
HOLIDAY_PATH = ROOT / 'data' / 'tw_market_holidays.json'
CACHE_PATH = DATA_DIR / 'swing_exit_backtest_cache.json'
REPORT_PATH = DATA_DIR / 'swing_exit_backtest_report.json'

GATEWAY = 'http://127.0.0.1:5455'
REQUEST_TIMEOUT_SECONDS = 15
REQUEST_INTERVAL_SECONDS = 0.3
AFTER_CLOSE = wall_time(13, 35)
TAIPEI = ZoneInfo('Asia/Taipei')


def require_after_close(now: datetime | None = None) -> None:
    """Fail closed before 13:35 Taiwan time; called before loading run inputs."""
    local_now = now or datetime.now(TAIPEI)
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=TAIPEI)
    else:
        local_now = local_now.astimezone(TAIPEI)
    if local_now.time().replace(tzinfo=None) < AFTER_CLOSE:
        raise RuntimeError('runner is disabled before 13:35 Asia/Taipei')


def next_trading_day(source_date: str, holiday_calendar: Mapping) -> str:
    """Advance one calendar day, skipping weekends and listed TW market holidays."""
    try:
        source = date.fromisoformat(source_date)
    except ValueError:
        raise ValueError(f'invalid source date: {source_date}') from None

    candidate = source + timedelta(days=1)
    for _ in range(370):
        year_data = holiday_calendar.get(str(candidate.year))
        if not isinstance(year_data, dict) or not isinstance(year_data.get('days'), list):
            raise ValueError(
                f'calendar missing for {candidate.year}; refusing to guess trading days'
            )
        if candidate.weekday() < 5 and candidate.isoformat() not in year_data['days']:
            return candidate.isoformat()
        candidate += timedelta(days=1)
    raise ValueError(f'no next trading day found after {source_date}')


def load_candidate_pairs(
    swing_track: Mapping,
    holiday_calendar: Mapping,
    as_of: str | date | None = None,
) -> list[dict]:
    as_of_date = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    as_of_date = as_of_date or date.today()
    pairs = []
    for source_date in sorted(swing_track):
        entry = swing_track[source_date]
        if not isinstance(entry, dict):
            continue
        session_date = next_trading_day(source_date, holiday_calendar)
        if date.fromisoformat(session_date) > as_of_date:
            continue
        for candidate in entry.get('candidates', []):
            if not isinstance(candidate, dict) or candidate.get('passed') is not True:
                continue
            code = str(candidate.get('code') or '').strip()
            if not code:
                continue
            pairs.append({
                'source_date': source_date,
                'session_date': session_date,
                'code': code,
                'name': candidate.get('name') or code,
                'baseline': candidate.get('close'),
            })
    return pairs


def fetch_intraday(code: str, session_date: str) -> dict:
    query = urlencode({'code': code, 'date': session_date})
    request = Request(f'{GATEWAY}/intraday?{query}', method='GET')
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        payload = json.loads(response.read())
    if not isinstance(payload, dict):
        raise ValueError('gateway response is not a JSON object')
    return payload


def get_cached_response(
    code: str,
    session_date: str,
    cache: dict,
    fetcher: Callable[[str, str], dict],
    save_cache: Callable[[dict], None],
) -> tuple[dict, bool]:
    """Reuse successful responses; retry previously failed/missing cache entries."""
    key = f'{code}|{session_date}'
    cached = cache.get(key)
    if isinstance(cached, dict) and cached.get('ok') is True:
        return cached, True

    try:
        response = fetcher(code, session_date)
        if not isinstance(response, dict):
            response = {'ok': False, 'error': 'invalid response object'}
    except Exception as exc:
        response = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
    cache[key] = response
    save_cache(cache)
    return response, False


def extract_session_bars(
    points: object,
) -> tuple[list[dict] | None, list[str], str | None]:
    """Convert gateway close/low/volume points without inventing missing minutes."""
    if not isinstance(points, list):
        return None, [], 'points is not a list'

    by_time = {}
    for point in points:
        if not isinstance(point, dict):
            return None, [], 'point is not an object'
        minute = point.get('t')
        if minute not in SESSION_TIMES:
            continue
        if minute in by_time:
            return None, [], f'duplicate minute {minute}'
        close = point.get('close', point.get('price'))
        if close is None or point.get('low') is None or point.get('volume') is None:
            return None, [], f'incomplete OHLCV fields at {minute}'
        by_time[minute] = {
            't': minute,
            # /intraday currently supplies close ("price"), low and volume but
            # no bar open. Keep it unknown; compare_session labels the stop fill.
            'open': point.get('open'),
            'low': point['low'],
            'close': close,
            'volume': point['volume'],
        }

    missing = [minute for minute in SESSION_TIMES if minute not in by_time]
    if missing:
        return None, missing, None
    return [by_time[minute] for minute in SESSION_TIMES], [], None


def summarize(
    rows: Sequence[dict],
    skipped: Sequence[dict],
    total_pairs: int,
    cache_hits: int = 0,
    requests_made: int = 0,
) -> dict:
    gross = {}
    for strategy in ('fixed_0910', 'rules_plus_0910'):
        values = [
            float(row['exits'][strategy]['return_pct'])
            for row in rows
        ]
        gross[strategy] = {
            'count': len(values),
            'mean_return_pct': round(statistics.mean(values), 4) if values else None,
            'median_return_pct': round(statistics.median(values), 4) if values else None,
            'positive_rate_pct': (
                round(sum(value > 0 for value in values) / len(values) * 100, 2)
                if values else None
            ),
            'best_return_pct': round(max(values), 4) if values else None,
            'worst_return_pct': round(min(values), 4) if values else None,
        }
    return {
        'pairs_total': total_pairs,
        'pairs_completed': len(rows),
        'pairs_skipped': len(skipped),
        'cache_hits': cache_hits,
        'requests_made': requests_made,
        'gross': gross,
        'net_estimate': None,
        'slippage_assumption': None,
        'fees_and_tax_included': False,
        'performance_scope': 'Historical modeled gross returns; not actual fills or personalized advice.',
    }


def _valid_baseline(value: object) -> bool:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False
    return isfinite(numeric) and numeric > 0


def run_pairs(
    pairs: Sequence[dict],
    cache: dict,
    save_cache: Callable[[dict], None],
    fetcher: Callable[[str, str], dict] = fetch_intraday,
    progress: Callable[[str], None] = print,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict:
    completed = []
    skipped = []
    cache_hits = 0
    requests_made = 0

    for index, pair in enumerate(pairs, start=1):
        code = pair['code']
        session_date = pair['session_date']
        label = f"{index}/{len(pairs)} {pair['source_date']}→{session_date} {code}"
        if not _valid_baseline(pair.get('baseline')):
            skipped.append({**pair, 'reason': 'invalid baseline'})
            progress(f'{label} SKIP invalid baseline')
            continue

        key = f'{code}|{session_date}'
        was_cached = (
            isinstance(cache.get(key), dict) and cache[key].get('ok') is True
        )
        progress(f'{label} {"CACHE" if was_cached else "FETCH"}')
        response, from_cache = get_cached_response(
            code, session_date, cache, fetcher, save_cache
        )
        if from_cache:
            cache_hits += 1
        else:
            requests_made += 1
            sleep_fn(REQUEST_INTERVAL_SECONDS)

        if response.get('ok') is not True:
            skipped.append({
                **pair,
                'reason': 'gateway error',
                'error': response.get('error', 'gateway returned ok=false'),
            })
            progress(f'{label} SKIP gateway error')
            continue

        bars, missing, error = extract_session_bars(response.get('points'))
        if error:
            skipped.append({**pair, 'reason': 'invalid bars', 'error': error})
            progress(f'{label} SKIP {error}')
            continue
        if missing:
            skipped.append({
                **pair,
                'reason': 'missing minute bars',
                'missing_minutes': missing,
            })
            progress(f'{label} SKIP missing {",".join(missing)}')
            continue

        try:
            exits = compare_session(bars, float(pair['baseline']))
        except (TypeError, ValueError) as exc:
            skipped.append({**pair, 'reason': 'invalid bars', 'error': str(exc)})
            progress(f'{label} SKIP invalid bars: {exc}')
            continue

        completed.append({
            **pair,
            'exits': {name: asdict(value) for name, value in exits.items()},
        })
        progress(
            f'{label} DONE fixed={exits["fixed_0910"].return_pct:+.2f}% '
            f'rules={exits["rules_plus_0910"].return_pct:+.2f}% '
            f'({exits["rules_plus_0910"].reason})'
        )

    summary = summarize(
        completed, skipped, len(pairs), cache_hits=cache_hits,
        requests_made=requests_made,
    )
    return {
        'summary': summary,
        'results': completed,
        'skipped': skipped,
        'assumptions': {
            'baseline': 'candidate close from swing_track.json',
            'time_exit': '09:10 end-labeled bar close for the 09:09-09:10 interval',
            'stop_fill': (
                'stop price; gateway /intraday has no minute open, so gap-through '
                'fills cannot be modeled'
            ),
            'other_signal_fills': 'confirming minute close',
            'costs': 'gross only; commissions, tax and slippage not estimated',
        },
    }


def _read_json(path: Path) -> dict:
    with path.open(encoding='utf-8') as file:
        return json.load(file)


def _write_json_under_data(path: Path, payload: dict) -> None:
    if path.parent != DATA_DIR:
        raise ValueError('cache/report output must remain directly under telebot/data')
    temp_path = path.with_name(f'.{path.name}.tmp')
    with temp_path.open('w', encoding='utf-8') as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write('\n')
    os.replace(temp_path, path)


def main() -> int:
    # The time gate precedes all file loading and, critically, any gateway request.
    try:
        require_after_close()
    except RuntimeError as exc:
        print(f'BLOCKED: {exc}', file=sys.stderr)
        return 2

    swing_track = _read_json(SWING_TRACK_PATH)
    holiday_calendar = _read_json(HOLIDAY_PATH)
    pairs = load_candidate_pairs(
        swing_track, holiday_calendar, as_of=date.today().isoformat()
    )
    cache = _read_json(CACHE_PATH) if CACHE_PATH.exists() else {}
    if not isinstance(cache, dict):
        raise ValueError(f'invalid cache format: {CACHE_PATH}')

    print(
        f'After-close backtest: {len(pairs)} candidate/date pairs; '
        f'sequential requests, {REQUEST_TIMEOUT_SECONDS}s timeout each.',
        flush=True,
    )
    started = time.monotonic()
    report = run_pairs(
        pairs,
        cache,
        lambda value: _write_json_under_data(CACHE_PATH, value),
    )
    report['created_at_taipei'] = datetime.now(TAIPEI).isoformat(timespec='seconds')
    report['source_files'] = {
        'swing_track': str(SWING_TRACK_PATH.relative_to(ROOT)),
        'holiday_calendar': str(HOLIDAY_PATH.relative_to(ROOT)),
    }
    report['elapsed_seconds'] = round(time.monotonic() - started, 1)
    _write_json_under_data(REPORT_PATH, report)

    summary = report['summary']
    print(
        f"Finished in {report['elapsed_seconds']:.1f}s: "
        f"{summary['pairs_completed']} completed, {summary['pairs_skipped']} skipped, "
        f"{summary['cache_hits']} cache hits, {summary['requests_made']} requests."
    )
    print(f'Report: {REPORT_PATH}')
    print('Gross only: no net estimate, fee-floor assumption, or slippage claim.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
