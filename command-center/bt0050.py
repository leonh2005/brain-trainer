# -*- coding: utf-8 -*-
"""0050 回測引擎（純標準函式庫；讀 ~/CCProject/backtest-0050/0050.db）。

策略
  buyhold  買進持有：期間首日收盤買進，持有到底
  dca      定期定額：每月首個交易日投入固定金額
  ma       均線擇時：收盤 > N 日均線 → 持有，跌破 → 空手（當日收盤換手）

全部用還原價 adj_close（已含 32 次除息＋ 2025-06-18 1 拆 4）計算，含息再投資。
"""
import math
import os
import sqlite3
from datetime import date

DB_PATH = os.path.expanduser('~/CCProject/backtest-0050/0050.db')
TRADING_DAYS_YEAR = 252


def _conn():
    return sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)


def all_daily() -> list:
    con = _conn()
    try:
        rows = con.execute(
            'SELECT date, open, high, low, close, adj_close, volume, amount '
            'FROM daily ORDER BY date').fetchall()
    finally:
        con.close()
    return [{'date': r[0], 'open': r[1], 'high': r[2], 'low': r[3], 'close': r[4],
             'adj_close': r[5], 'volume': r[6], 'amount': r[7]} for r in rows]


def load_dividends() -> list:
    con = _conn()
    try:
        rows = con.execute(
            'SELECT ex_date, cash, payment_date FROM dividends ORDER BY ex_date').fetchall()
    finally:
        con.close()
    return [{'ex_date': r[0], 'cash': r[1], 'payment_date': r[2] or ''} for r in rows]


def annual_returns() -> list:
    """歷年報酬（年終還原價 vs 前一年年終；2003 自上市首日起算）。"""
    rows = all_daily()
    years = {}
    for r in rows:
        years.setdefault(r['date'][:4], []).append(r['adj_close'])
    out = []
    prev = None
    for y in sorted(years):
        vals = years[y]
        base = vals[0] if prev is None else prev
        out.append({'year': y, 'return_pct': round((vals[-1] / base - 1) * 100, 2)})
        prev = vals[-1]
    return out


def _max_drawdown(values) -> float:
    peak = None
    mdd = 0.0
    for v in values:
        if peak is None or v > peak:
            peak = v
        if peak and peak > 0:
            mdd = min(mdd, v / peak - 1)
    return round(mdd * 100, 2)


def _risk_stats(equity: list) -> dict:
    rets = [equity[i] / equity[i - 1] - 1 for i in range(1, len(equity)) if equity[i - 1] > 0]
    n = len(rets)
    if n < 2:
        return {'vol_pct': None, 'sharpe': None}
    mean = sum(rets) / n
    var = sum((x - mean) ** 2 for x in rets) / (n - 1)
    sd = math.sqrt(var)
    return {
        'vol_pct': round(sd * math.sqrt(TRADING_DAYS_YEAR) * 100, 2),
        'sharpe': round(mean / sd * math.sqrt(TRADING_DAYS_YEAR), 2) if sd > 0 else None,
    }


def _years_between(d0: str, d1: str) -> float:
    return (date.fromisoformat(d1) - date.fromisoformat(d0)).days / 365.25


def _irr(cashflows: list):
    """年化 IRR（bisection）：cashflows = [(iso_date, amount)]，投入為負、期末市值為正。"""
    if not cashflows:
        return None
    t0 = date.fromisoformat(cashflows[0][0])

    def npv(rate):
        return sum(amt / (1 + rate) ** ((date.fromisoformat(d) - t0).days / 365.25)
                   for d, amt in cashflows)

    lo, hi = -0.9999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-6:
            return mid
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def run_backtest(strategy: str = 'buyhold', start: str = None, end: str = None,
                 initial: float = 1_000_000, ma: int = 20, monthly: float = 10_000) -> dict:
    if strategy not in ('buyhold', 'dca', 'ma'):
        raise ValueError(f'未知策略 {strategy}')
    rows = all_daily()
    if not rows:
        raise ValueError('0050.db 沒有資料')
    first, last = rows[0]['date'], rows[-1]['date']
    start = max(start or first, first)
    end = min(end or last, last)
    if start > end:
        raise ValueError('期間錯誤：start > end')
    initial = float(initial or 1_000_000)
    if initial <= 0:
        raise ValueError('初始資金需 > 0')

    idx_start = next((i for i, r in enumerate(rows) if r['date'] >= start), None)
    idx_end = next((i for i in range(len(rows) - 1, -1, -1) if rows[i]['date'] <= end), None)
    if idx_start is None or idx_end is None or idx_start > idx_end:
        raise ValueError('期間內沒有交易日')
    seg = rows[idx_start:idx_end + 1]
    yrs = _years_between(seg[0]['date'], seg[-1]['date'])
    trades = []
    extra = {}

    if strategy == 'buyhold':
        shares = initial / seg[0]['adj_close']
        equity = [round(shares * r['adj_close']) for r in seg]
        total = equity[-1] / initial - 1
        extra = {'initial': initial, **_risk_stats(equity)}

    elif strategy == 'dca':
        monthly = float(monthly or 10_000)
        shares = 0.0
        invested = 0.0
        months = 0
        last_month = None
        equity = []
        cashflows = []
        for r in seg:
            m = r['date'][:7]
            if m != last_month:
                shares += monthly / r['adj_close']
                invested += monthly
                months += 1
                cashflows.append((r['date'], -monthly))
                last_month = m
            equity.append(round(shares * r['adj_close']))
        final = equity[-1]
        total = final / invested - 1
        irr = _irr(cashflows + [(seg[-1]['date'], final)])
        extra = {'invested': round(invested), 'months': months, 'irr_pct': round(irr * 100, 2) if irr is not None else None}

    else:  # ma
        n = int(ma or 20)
        if n < 2:
            raise ValueError('均線天數需 >= 2')
        adj = [r['adj_close'] for r in rows]
        ma_vals = [None] * len(rows)
        running = 0.0
        for i, v in enumerate(adj):
            running += v
            if i >= n:
                running -= adj[i - n]
            if i >= n - 1:
                ma_vals[i] = running / n

        cash = initial
        shares = 0.0
        entry_date = entry_px = None
        holding_days = 0
        equity = []
        for i in range(idx_start, idx_end + 1):
            px = rows[i]['adj_close']
            m = ma_vals[i]
            if m is not None:
                if shares == 0 and px > m:
                    shares = cash / px
                    entry_date, entry_px = rows[i]['date'], px
                    cash = 0.0
                elif shares > 0 and px < m:
                    cash = shares * px
                    trades.append({'entry_date': entry_date, 'entry_price': round(entry_px, 2),
                                   'exit_date': rows[i]['date'], 'exit_price': round(px, 2),
                                   'return_pct': round((px / entry_px - 1) * 100, 2),
                                   'open': False})
                    shares = 0.0
            if shares > 0:
                holding_days += 1
            equity.append(round(shares * px if shares else cash))
        if shares > 0:
            px = rows[idx_end]['adj_close']
            trades.append({'entry_date': entry_date, 'entry_price': round(entry_px, 2),
                           'exit_date': None, 'exit_price': None,
                           'return_pct': round((px / entry_px - 1) * 100, 2), 'open': True})
        closed = [t for t in trades if not t['open']]
        wins = [t for t in closed if t['return_pct'] > 0]
        total = equity[-1] / initial - 1
        extra = {
            'initial': initial, **_risk_stats(equity),
            'trades': len(closed),
            'win_rate_pct': round(len(wins) / len(closed) * 100, 1) if closed else None,
            'avg_trade_pct': round(sum(t['return_pct'] for t in closed) / len(closed), 2) if closed else None,
            'exposure_pct': round(holding_days / len(seg) * 100, 1),
        }

    final_equity = equity[-1]
    metrics = {
        'total_return_pct': round(total * 100, 2),
        'cagr_pct': round(((final_equity / initial) ** (1 / yrs) - 1) * 100, 2) if yrs > 0 and strategy != 'dca' else extra.get('irr_pct'),
        'max_drawdown_pct': _max_drawdown(equity),
        'final_equity': final_equity,
    }
    metrics.update(extra)

    return {
        'ok': True,
        'params': {'strategy': strategy, 'start': seg[0]['date'], 'end': seg[-1]['date'],
                   'initial': initial, 'ma': n if strategy == 'ma' else None,
                   'monthly': monthly if strategy == 'dca' else None},
        'metrics': metrics,
        'curve': {'dates': [r['date'] for r in seg], 'equity': equity},
        'trades': trades if strategy == 'ma' else [],
        'annual': annual_returns(),
        'dividends': load_dividends(),
        'db': {'first_date': first, 'last_date': last, 'rows': len(rows)},
    }


def snapshot() -> dict:
    """主控台卡片用摘要：最新收盤、漲跌、全期年化、今年以來。"""
    rows = all_daily()
    if len(rows) < 2:
        raise ValueError('0050.db 資料不足')
    last, prev = rows[-1], rows[-2]
    first = rows[0]
    yrs = _years_between(first['date'], last['date'])
    cagr = ((last['adj_close'] / first['adj_close']) ** (1 / yrs) - 1) * 100 if yrs > 0 else None
    # 今年以來：去年最後一個交易日 → 最新
    y = last['date'][:4]
    prior = None
    for r in rows:
        if r['date'][:4] < y:
            prior = r
        else:
            break
    ytd = round((last['adj_close'] / (prior['adj_close'] if prior else first['adj_close']) - 1) * 100, 2)
    return {
        'date': last['date'], 'close': last['close'],
        'change_pct': round((last['close'] / prev['close'] - 1) * 100, 2),
        'cagr_pct': round(cagr, 2) if cagr is not None else None,
        'ytd_pct': ytd,
        'total_return_pct': round((last['adj_close'] / first['adj_close'] - 1) * 100, 1),
        'first_date': first['date'], 'rows': len(rows),
    }
