# -*- coding: utf-8 -*-
"""共用執行引擎：所有策略/共振用同一套成交、成本、風控、排序與績效計算。

規格對齊：§7 成交假設、§8 成本、§9 風控、§12 績效、§13 交易紀錄。
簡化註記（shortcut）：漲跌停只擋「次日開盤接近漲停不進場」；同棒先停損、滑價 1 tick、
手續費最低 20 元、證交稅 0.3%、最多 10 檔、單筆風險 0.5%、最低 RR 由訊號端檢查。
"""
import json

import numpy as np

import config
import data


def _fee(amount):
    return max(config.FEE_MIN, amount * config.FEE_RATE)


def _tick(p):
    return config.tick_size(p)


def _round_tick(p):
    """價格對齊台股 tick（與 signals._round_tick 相同）。"""
    t = _tick(p)
    return round(round(p / t) * t, 2)


class Position:
    __slots__ = ('code', 'strategy', 'signal_date', 'entry_date', 'entry_idx', 'entry_price',
                 'init_price', 'init_stop', 'init_shares', 'stop', 'targets', 'shares', 'units',
                 'meta', 'exit_rule', 'trail_days', 'add_step', 'max_units', 'next_add',
                 'mae', 'mfe', 'cost_total', 'lots')

    def __init__(self, sig, entry_price, shares, entry_idx):
        self.code = sig['code']; self.strategy = sig['strategy']
        self.signal_date = sig['date']; self.entry_date = None; self.entry_idx = entry_idx
        self.entry_price = entry_price; self.init_price = entry_price
        self.stop = float(sig['stop_ref']); self.init_stop = self.stop
        self.targets = [float(x) for x in sig.get('targets') or []]
        self.shares = shares; self.init_shares = shares; self.units = 1
        self.meta = sig.get('meta') or {}
        self.exit_rule = sig.get('exit_rule', 'fixed')
        self.trail_days = int(self.meta.get('trail_days') or 0)
        self.add_step = float(self.meta.get('add_step') or 0)
        self.max_units = int(self.meta.get('max_units') or 1)
        self.next_add = entry_price + self.add_step if self.exit_rule == 'turtle' and self.add_step > 0 else None
        self.mae = 0.0; self.mfe = 0.0; self.cost_total = 0.0
        self.lots = []   # 個別進場記錄（初始 + 海龜加碼）：[{'date','price','shares'}]


def priority_key(sig):
    """規格 §9 固定排序（額度不足時）：
    1 共振層級高 → 2 策略分數高 → 3 20 日均成交額大
    → 4 技術（股價在三條均線上＋近期有向上跳空）→ 5 代號小。
    """
    return (-int(sig.get('res_count', 1)), -float(sig.get('score') or 0),
            -float(sig.get('turn20') or 0), -int(sig.get('tech') or 0), sig['code'])


def run_experiment(signals, dates, conn, table=None, turtle_mode='user'):
    """turtle_mode：
    - 'user'（主策略）：加碼每日最多 1 次、進場當日不加、加碼關卡以關卡價 +½N 累加、停損固定不動。
    - 'orig'（原版海龜對照組）：以實際成交價 +½N 為下一關卡、單日可連續加碼到上限、進場當日可加、
      每次加碼後停損上移到「最新單位成交價 − 2N」。
    """
    table = table or config.TABLE
    date_index = {d: i for i, d in enumerate(dates)}
    sigs_by_date = {}
    for s in signals:
        i = date_index.get(s['date'])
        if i is None:
            continue
        s['res_count'] = s.get('res_count', 1)
        sigs_by_date.setdefault(i, []).append(s)

    bars_cache = {}
    idx_cache = {}

    def bars_of(code):
        if code not in bars_cache:
            bars = data.load_bars(conn, code, table)
            bars_cache[code] = bars
            idx_cache[code] = {b[0]: k for k, b in enumerate(bars)}
        return bars_cache[code]

    def turtle_add_orig(pos, high, d, cash):
        """原始海龜加碼（Curtis Faith, Original Turtle Rules，對照組）：
        ・每 +½N 加一單位，關卡以上一筆實際成交價為基準
        ・最多 4 單位（pos.max_units）
        ・同一天可連續加（原版：波動快時單日可加滿 4 單位）
        ・加碼後停損上移到「最新單位成交價 − 2N」
        回傳更新後的現金。
        """
        n = float(pos.meta.get('N') or 0)
        while pos.next_add is not None and pos.units < pos.max_units and high >= pos.next_add:
            add_px = pos.next_add + config.SLIPPAGE_TICKS * _tick(pos.next_add)
            unit_shares = pos.init_shares
            add_cost = unit_shares * add_px
            add_fee = _fee(add_cost)
            if add_cost + add_fee > cash:
                pos.next_add = None
                break
            cash -= add_cost + add_fee
            pos.cost_total += add_cost + add_fee
            old_val = pos.entry_price * pos.shares
            pos.units += 1
            pos.shares += unit_shares
            pos.entry_price = (old_val + add_px * unit_shares) / pos.shares
            pos.next_add = round(add_px + pos.add_step, 2)
            pos.lots.append({'date': d, 'price': round(add_px, 2), 'shares': unit_shares})
            if n > 0:
                pos.stop = _round_tick(add_px - config.TT_STOP_N * n)
        return cash

    def turtle_add_user(pos, high, d, cash):
        """主策略（使用者版）：每日最多加碼 1 次、關卡以關卡價 +½N 累加、停損固定不動。"""
        if pos.next_add is not None and pos.units < pos.max_units and high >= pos.next_add:
            add_px = pos.next_add + config.SLIPPAGE_TICKS * _tick(pos.next_add)
            unit_shares = pos.init_shares
            add_cost = unit_shares * add_px
            add_fee = _fee(add_cost)
            if add_cost + add_fee <= cash:
                cash -= add_cost + add_fee
                pos.cost_total += add_cost + add_fee
                old_val = pos.entry_price * pos.shares
                pos.units += 1
                pos.shares += unit_shares
                pos.entry_price = (old_val + add_px * unit_shares) / pos.shares
                pos.next_add += pos.add_step
                pos.lots.append({'date': d, 'price': round(add_px, 2), 'shares': unit_shares})
            else:
                pos.next_add = None
        return cash

    cash = config.CAPITAL
    positions = {}
    trades = []
    equity_curve = []
    pending = []
    last_close = {}
    tid = 0

    for t in range(60, len(dates)):
        d = dates[t]

        # 1) 開盤：執行昨日訊號進場（依固定優先序）
        cand = sorted(pending, key=priority_key)
        pending = []
        equity_open = cash + sum(pos.shares * last_close.get(code, pos.entry_price)
                                 for code, pos in positions.items())
        for sig in cand:
            code = sig['code']
            if code in positions or len(positions) >= config.MAX_POSITIONS:
                if len(positions) >= config.MAX_POSITIONS:
                    break
                continue
            bars = bars_of(code)
            bidx = idx_cache[code].get(d)
            if bidx is None or bidx <= 0:
                continue
            prev_close = bars[bidx - 1][4] or bars[bidx][1]
            op = bars[bidx][1]
            if not op or op <= 0:
                continue
            if prev_close and op >= prev_close * 1.098:  # 漲停不追
                continue
            entry_px = op + config.SLIPPAGE_TICKS * _tick(op)
            stop = float(sig['stop_ref'])
            risk_per_share = entry_px - stop
            if risk_per_share <= 0:
                continue
            shares = int((equity_open * config.RISK_PCT) / risk_per_share)
            if shares <= 0:
                continue
            cost = shares * entry_px
            fee = _fee(cost)
            if cost + fee > cash:  # 現金不足就不進場（不負現金、不縮成 1 股）
                continue
            cash -= cost + fee
            pos = Position(sig, entry_px, shares, bidx)
            pos.entry_date = d
            pos.cost_total = cost + fee
            pos.lots.append({'date': d, 'price': round(entry_px, 2), 'shares': shares})
            positions[code] = pos
            last_close[code] = entry_px

        # 2) 盤中/收盤：出場與海龜加碼
        for code in list(positions.keys()):
            pos = positions[code]
            bars = bars_of(code)
            bidx = idx_cache[code].get(d)
            if bidx is None:
                continue
            o_, h_, l_, c_ = bars[bidx][1], bars[bidx][2], bars[bidx][3], bars[bidx][4]
            if bidx <= pos.entry_idx:
                # 原版海龜（對照組）：進場當天若繼續走高，也照 ½N 間隔加碼（停損檢查仍從次日才開始）
                if pos.exit_rule == 'turtle' and turtle_mode == 'orig':
                    cash = turtle_add_orig(pos, h_, d, cash)
                last_close[code] = c_
                pos.mfe = max(pos.mfe, (h_ - pos.entry_price) * pos.shares)
                pos.mae = min(pos.mae, (l_ - pos.entry_price) * pos.shares)
                continue
            pos.mfe = max(pos.mfe, (h_ - pos.entry_price) * pos.shares)
            pos.mae = min(pos.mae, (l_ - pos.entry_price) * pos.shares)
            exit_px = None; reason = None
            # 先停損（同棒先停損）
            if l_ <= pos.stop:
                exit_px = min(o_, pos.stop) - config.SLIPPAGE_TICKS * _tick(pos.stop)
                reason = 'stop'
            elif pos.exit_rule == 'turtle':
                if turtle_mode == 'orig':
                    cash = turtle_add_orig(pos, h_, d, cash)
                else:
                    cash = turtle_add_user(pos, h_, d, cash)
                td = pos.trail_days
                if td > 0 and bidx - td >= 0:
                    trail_low = min(x[3] for x in bars[bidx - td:bidx])
                    if c_ < trail_low:
                        exit_px = c_ - config.SLIPPAGE_TICKS * _tick(c_)
                        reason = 'trail'
            else:
                if pos.targets and h_ >= pos.targets[0]:
                    exit_px = max(o_, pos.targets[0]) - config.SLIPPAGE_TICKS * _tick(pos.targets[0])
                    reason = 'target'
                elif bidx - pos.entry_idx >= config.MAX_HOLD_BARS:
                    exit_px = c_ - config.SLIPPAGE_TICKS * _tick(c_)
                    reason = 'time'

            if exit_px is None:
                last_close[code] = c_
                continue
            exit_px = max(0.01, round(exit_px, 2))
            proceeds = pos.shares * exit_px
            fee_sell = _fee(proceeds)
            tax = proceeds * config.TAX_RATE
            net_proceeds = proceeds - fee_sell - tax
            cash += net_proceeds
            tid += 1
            net_pnl = net_proceeds - pos.cost_total
            initial_risk = max(0.01, (pos.init_price - pos.init_stop) * pos.init_shares)
            trades.append({
                'trade_id': tid, 'symbol': code, 'strategy_combo': pos.strategy,
                'direction': 'long', 'signal_time': pos.signal_date, 'entry_time': pos.entry_date,
                'entry_price': round(pos.entry_price, 2), 'stop_price': round(pos.stop, 2),
                'exit_time': d, 'exit_price': exit_px, 'exit_reason': reason,
                'shares': pos.shares, 'units': pos.units,
                'gross_pnl': round(pos.shares * (exit_px - pos.entry_price), 0),
                'fees': round(_fee(pos.init_shares * pos.init_price) + fee_sell, 0),
                'tax': round(tax, 0), 'slippage': config.SLIPPAGE_TICKS,
                'net_pnl': round(net_pnl, 0), 'r_multiple': round(net_pnl / initial_risk, 2),
                'mae': round(pos.mae, 0), 'mfe': round(pos.mfe, 0),
                'holding_bars': bidx - pos.entry_idx, 'market_regime': '', 'sector': '',
                'signal_meta': json.dumps(pos.meta, ensure_ascii=False),
            })
            del positions[code]
            last_close.pop(code, None)

        # 3) 收盤後：今日訊號留待明日開盤進場
        pending.extend(sigs_by_date.get(t, []))

        # 4) 權益曲線
        mv = sum(pos.shares * last_close.get(code, pos.entry_price) for code, pos in positions.items())
        equity_curve.append((d, cash + mv))

    open_positions = []
    for code, pos in positions.items():
        bars = bars_of(code)
        last_px = bars[-1][4]
        open_positions.append({'code': code, 'strategy': pos.strategy, 'entry_date': pos.entry_date,
                               'entry_price': round(pos.entry_price, 2), 'last': last_px,
                               'shares': pos.shares, 'units': pos.units,
                               'entries': [dict(x) for x in pos.lots],
                               'unrealized': round((last_px - pos.entry_price) * pos.shares, 0)})
    return compute_metrics(trades, equity_curve, open_positions), trades, equity_curve, open_positions


def compute_metrics(trades, equity_curve, open_positions):
    n = len(trades)
    wins = [t for t in trades if t['net_pnl'] > 0]
    losses = [t for t in trades if t['net_pnl'] <= 0]
    gross_w = sum(t['net_pnl'] for t in wins)
    gross_l = -sum(t['net_pnl'] for t in losses)
    eq = [e for _, e in equity_curve]
    peak = config.CAPITAL; mdd = 0.0
    for v in eq:
        peak = max(peak, v); mdd = max(mdd, (peak - v) / peak * 100)
    last_eq = eq[-1] if eq else config.CAPITAL
    return {
        'trades': n,
        'win_rate': round(len(wins) / n * 100, 1) if n else None,
        'avg_r': round(sum(t['r_multiple'] for t in trades) / n, 3) if n else None,
        'avg_win': round(sum(t['net_pnl'] for t in wins) / len(wins), 0) if wins else None,
        'avg_loss': round(sum(t['net_pnl'] for t in losses) / len(losses), 0) if losses else None,
        'profit_factor': round(gross_w / gross_l, 2) if gross_l > 0 else None,
        'total_pnl': round(sum(t['net_pnl'] for t in trades), 0),
        'total_return_pct': round((last_eq / config.CAPITAL - 1) * 100, 2),
        'max_drawdown_pct': round(mdd, 2),
        'avg_hold_bars': round(sum(t['holding_bars'] for t in trades) / n, 1) if n else None,
        'costs_total': round(sum(t['fees'] + t['tax'] for t in trades), 0),
        'open_positions': len(open_positions),
        'open_unrealized': round(sum(p['unrealized'] for p in open_positions), 0),
    }
