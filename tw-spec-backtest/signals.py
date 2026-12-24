# -*- coding: utf-8 -*-
"""日線策略訊號：SNR-A、金亨俊新高上升陰線法、完整海龜。

所有訊號都在收盤後成立，最早下一交易日開盤進場（規格 §3）。
輸出統一格式（規格 §5）：code/date/strategy/direction/entry_ref/stop_ref/targets/score/meta。
"""
import numpy as np

import config


def _ma(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.r_[0.0, x])
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def _atr(o, h, l, c, n):
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.r_[c[0], c[:-1]]), np.abs(l - np.r_[c[0], c[:-1]])))
    cs = np.cumsum(np.r_[0.0, tr])
    out = np.full(len(c), np.nan)
    out[n:] = (cs[n + 1:] - cs[1:-n]) / n
    return out


def _turnover20(c, v):
    t = c * v
    cs = np.cumsum(np.r_[0.0, t])
    out = np.full(len(c), np.nan)
    out[19:] = (cs[20:] - cs[:-20]) / 20
    return out


def _round_tick(p):
    t = config.tick_size(p)
    return round(round(p / t) * t, 2)


def _base_ok(i, c, turn20):
    return (not np.isnan(c[i]) and c[i] >= config.MIN_PRICE
            and not np.isnan(turn20[i]) and turn20[i] >= config.MIN_TURNOVER_20D)


def _tech_flags(i, o, h, c, ma5, ma10, ma20):
    """優先排序 #4：股價在三條均線上、近幾根有向上跳空。"""
    above = (c[i] > ma5[i] > 0) and (c[i] > ma10[i] > 0) and (c[i] > ma20[i] > 0)
    gap = False
    for k in range(max(1, i - config.TECH_GAP_LOOKBACK + 1), i + 1):
        if o[k] > h[k - 1]:
            gap = True
            break
    return int(above) + int(gap)  # 0..2


# ── SNR-A（日線；版本一：收盤價 pivot）────────────────────────────
def signals_snr(o, h, l, c, v, dates, turn20):
    n = len(c)
    out = []
    if n < 80:
        return out
    ma20 = _ma(c, 20)
    atr = _atr(o, h, l, c, config.SNR_ATR_N)
    vol20 = _ma(v, 20)
    pn = config.SNR_PIVOT_N
    levels = []
    # 收盤價 pivot：左右各 pn 根嚴格轉折；confirm_idx = i + pn 才能用
    for i in range(pn, n - pn):
        left, right = c[i - pn:i], c[i + 1:i + pn + 1]
        if c[i] < left.min() and c[i] < right.min():
            levels.append({'kind': 'V', 'price': float(c[i]), 'confirm': i + pn,
                           'state': 'FRESH', 'touches': 0})
        elif c[i] > left.max() and c[i] > right.max():
            levels.append({'kind': 'A', 'price': float(c[i]), 'confirm': i + pn,
                           'state': 'FRESH', 'touches': 0})
    levels.sort(key=lambda x: x['confirm'])
    li = 0
    active = []
    for t in range(60, n):
        while li < len(levels) and levels[li]['confirm'] <= t:
            active.append(levels[li]); li += 1
        active = [lv for lv in active if t - lv['confirm'] <= config.SNR_MAX_AGE]
        if np.isnan(atr[t]) or atr[t] <= 0 or not _base_ok(t, c, turn20):
            continue
        a = atr[t]
        zone = config.SNR_ZONE_ATR * a
        buf = config.SNR_BREAK_ATR * a
        for lv in active:
            lv['touched_now'] = False
            if lv['confirm'] >= t:
                continue
            p = lv['price']
            # 支撐（V-level 或 A 突破後轉支撐 RBS）
            if lv['kind'] == 'V' and lv['state'] in ('FRESH', 'UNFRESH'):
                if c[t] < p - buf:
                    lv['state'] = 'EXPIRED'
                    continue
                if l[t] <= p + zone and h[t] >= p - zone:
                    # 回測支撐區：收盤站回 level 上 + 收紅 K + 站上 MA20
                    if (lv['state'] == 'FRESH' and c[t] >= p and c[t] > o[t]
                            and not np.isnan(ma20[t]) and c[t] > ma20[t]):
                        raw = 20  # Fresh
                        raw += 20 if (ma20[t] > 0 and c[t] > ma20[t]) else 0
                        raw += 15 if (c[t] > o[t] and l[t] <= p + zone and c[t] >= p) else 0
                        raw += 10 if (vol20[t] > 0 and v[t] >= 1.2 * vol20[t]) else 0
                        score = round(raw / 65 * 100, 1)  # 日線可用構面：Fresh20+方向20+反轉15+量能10=65
                        if score >= config.SNR_SCORE_SCALED_MIN:
                            entry = float(c[t])
                            stop = p - zone - config.SNR_STOP_EXTRA_ATR * a
                            # 最近尚未跌破的 A-level 當目標
                            res = sorted(x['price'] for x in active
                                         if x['kind'] == 'A' and x['state'] != 'EXPIRED'
                                         and x['price'] > entry and x is not lv)
                            if res:
                                target = res[0]
                                if entry > stop and (target - entry) / (entry - stop) >= config.MIN_RR:
                                    out.append({
                                        'code': None, 'date': dates[t], 'i': t, 'strategy': 'SNR',
                                        'direction': 'long', 'entry_ref': round(entry, 2),
                                        'stop_ref': _round_tick(stop), 'targets': [_round_tick(target)],
                                        'score': score, 'exit_rule': 'fixed',
                                        'meta': {'level': 'Fresh V-Level', 'level_price': p,
                                                 'touches': lv['touches']},
                                    })
                    lv['touches'] += 1
                    if lv['state'] == 'FRESH':
                        lv['state'] = 'UNFRESH'
            elif lv['kind'] == 'A' and lv['state'] in ('FRESH', 'UNFRESH'):
                # 阻力被收盤有效突破 → 轉 RBS（Fresh support）
                if c[t] > p + buf:
                    lv['kind'] = 'A_FLIP'
                    lv['state'] = 'FRESH'
                    lv['confirm'] = t
                    lv['touches'] = 0
                elif l[t] <= p + zone:
                    lv['state'] = 'UNFRESH'
            elif lv['kind'] == 'A_FLIP' and lv['state'] in ('FRESH', 'UNFRESH'):
                if c[t] < p - buf:
                    lv['state'] = 'EXPIRED'
                    continue
                if l[t] <= p + zone and h[t] >= p - zone and lv['state'] == 'FRESH':
                    if c[t] >= p and c[t] > o[t] and not np.isnan(ma20[t]) and c[t] > ma20[t]:
                        raw = 20 + 20 + 15  # Fresh + 方向 + RBS
                        raw += 15 if (c[t] > o[t] and l[t] <= p + zone and c[t] >= p) else 0
                        raw += 10 if (vol20[t] > 0 and v[t] >= 1.2 * vol20[t]) else 0
                        score = round(raw / 80 * 100, 1)
                        if score >= config.SNR_SCORE_SCALED_MIN:
                            entry = float(c[t])
                            stop = p - zone - config.SNR_STOP_EXTRA_ATR * a
                            res = sorted(x['price'] for x in active
                                         if x['kind'] == 'A' and x['state'] != 'EXPIRED'
                                         and x['price'] > entry)
                            if res:
                                target = res[0]
                                if entry > stop and (target - entry) / (entry - stop) >= config.MIN_RR:
                                    out.append({
                                        'code': None, 'date': dates[t], 'i': t, 'strategy': 'SNR',
                                        'direction': 'long', 'entry_ref': round(entry, 2),
                                        'stop_ref': _round_tick(stop), 'targets': [_round_tick(target)],
                                        'score': score, 'exit_rule': 'fixed',
                                        'meta': {'level': 'RBS Fresh', 'level_price': p,
                                                 'touches': 0},
                                    })
                    lv['touches'] += 1
                    lv['state'] = 'UNFRESH'
    return out


# ── 金亨俊新高上升陰線法 ────────────────────────────────────────
def signals_jinhyung(o, h, l, c, v, dates, turn20):
    n = len(c)
    out = []
    if n < 300:
        return out
    ma20 = _ma(c, 20)
    ma60 = _ma(c, 60)
    atr = _atr(o, h, l, c, 14)
    vol20 = _ma(v, 20)
    # 250 日收盤新高
    nh = np.zeros(n, bool)
    from numpy.lib.stride_tricks import sliding_window_view
    mx = sliding_window_view(c, config.JH_NEWHIGH_DAYS).max(axis=1)
    nh[config.JH_NEWHIGH_DAYS - 1:] = c[config.JH_NEWHIGH_DAYS - 1:] >= mx
    for t in range(260, n):
        if not _base_ok(t, c, turn20) or np.isnan(atr[t]) or atr[t] <= 0:
            continue
        # 過去 10 根內曾創 250 日新高
        j = None
        for k in range(t - 1, max(250, t - config.JH_HIGH_LOOKBACK) - 1, -1):
            if nh[k]:
                j = k
                break
        if j is None:
            continue
        hi_close = float(c[j])
        # 新高後 5 根內出現回檔陰線（收陰、回檔不超過 10%、守在 MA20 上）
        yin = None
        for k in range(max(j + 1, t - config.JH_PULLBACK_LOOKBACK), t):
            if c[k] < o[k] and c[k] <= hi_close * (1 + 1e-9):
                depth = (hi_close - float(c[k])) / hi_close * 100
                if depth <= config.JH_PULLBACK_MAX_PCT:
                    yin = k
                    break
        if yin is None:
            continue
        # 今天止跌轉強：收紅、收盤 > 昨收、站上 MA20（多頭排列優先）
        if not (c[t] > o[t] and c[t] > c[t - 1] and not np.isnan(ma20[t]) and c[t] > ma20[t]):
            continue
        entry = float(c[t])
        pull_low = float(l[yin:t + 1].min())
        stop = pull_low - 0.3 * float(atr[t])
        if entry <= stop:
            continue
        target = entry + config.JH_TARGET_R * (entry - stop)
        depth = (hi_close - float(c[yin])) / hi_close * 100
        recency = max(0.0, 1 - (t - j) / config.JH_HIGH_LOOKBACK)
        score = (30 * recency + 30 * max(0.0, 1 - depth / config.JH_PULLBACK_MAX_PCT)
                 + (20 if (ma20[t] > ma60[t]) else 10)
                 + (20 if vol20[t] > 0 and v[t] >= 1.2 * vol20[t] else (10 if vol20[t] > 0 and v[t] >= vol20[t] else 0)))
        out.append({
            'code': None, 'date': dates[t], 'i': t, 'strategy': 'JINHYUNG',
            'direction': 'long', 'entry_ref': round(entry, 2),
            'stop_ref': _round_tick(stop), 'targets': [_round_tick(target)],
            'score': round(score, 1), 'exit_rule': 'fixed',
            'meta': {'new_high_date': dates[j], 'yin_date': dates[yin],
                     'pullback_pct': round(depth, 2)},
        })
    return out


# ── 完整海龜（System 1: 20 日突破 / System 2: 55 日突破）──────────────
def signals_turtle(o, h, l, c, v, dates, turn20):
    n = len(c)
    out = []
    if n < 80:
        return out
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.r_[c[0], c[:-1]]), np.abs(l - np.r_[c[0], c[:-1]])))
    n20 = _atr(o, h, l, c, config.TT_N_DAYS)
    from numpy.lib.stride_tricks import sliding_window_view
    # 前 N 日最高價（不含當日）
    def prior_high(w):
        out_ = np.full(n, -np.inf)
        sw = sliding_window_view(h, w).max(axis=1)
        out_[w:] = sw[:-1]
        return out_
    hi20 = prior_high(config.TT_SYS1_ENTRY)
    hi55 = prior_high(config.TT_SYS2_ENTRY)
    last_s1_win = False
    last_s1_idx = -10**9
    parsed = []
    for t in range(60, n):
        if not _base_ok(t, c, turn20) or np.isnan(n20[t]) or n20[t] <= 0:
            continue
        br20 = c[t] > hi20[t]
        br55 = c[t] > hi55[t]
        if not (br20 or br55):
            continue
        system = 2 if br55 else 1
        # System 1 濾網：上一次 20 日突破若曾達 +2N 獲利就跳過
        if system == 1 and last_s1_win and t - last_s1_idx <= 60:
            continue
        sig = {
            'code': None, 'date': dates[t], 'i': t, 'strategy': 'TURTLE',
            'direction': 'long', 'entry_ref': round(float(c[t]), 2),
            'stop_ref': _round_tick(c[t] - config.TT_STOP_N * n20[t]),
            'targets': [], 'score': 100.0 if system == 2 else 80.0,
            'exit_rule': 'turtle',
            'meta': {'system': system, 'N': round(float(n20[t]), 2),
                     'trail_days': config.TT_SYS2_EXIT if system == 2 else config.TT_SYS1_EXIT,
                     'add_step': round(config.TT_ADD_STEP_N * float(n20[t]), 2),
                     'max_units': config.TT_MAX_UNITS},
        }
        out.append(sig); parsed.append((t, sig, float(n20[t])))
        if system == 1:
            # 評估這次 S1 突破是否會先到 +2N（決定下一次 S1 是否跳過）
            ent = None; win = False
            if t + 1 < n:
                ent = o[t + 1] if o[t + 1] else c[t + 1]
                stp = ent - config.TT_STOP_N * n20[t]
                tgt = ent + config.TT_STOP_N * n20[t]
                for k in range(t + 2, min(n, t + 2 + 20)):
                    if l[k] <= stp:
                        break
                    if h[k] >= tgt:
                        win = True; break
            last_s1_win = win
            last_s1_idx = t
    return out


def generate_all(conn, table=None):
    """回傳 all_signals（含 priority 欄位 turn20/tech）與所有交易日清單。"""
    import data
    table = table or config.TABLE
    dates = data.trading_dates(conn, table)
    date_idx = {d: i for i, d in enumerate(dates)}
    codes = data.code_universe(conn, table)
    all_sigs = []
    rng = np.random.default_rng(42)
    for code in codes:
        bars = data.load_bars(conn, code, table)
        if len(bars) < 260:
            continue
        o = np.array([b[1] or np.nan for b in bars], float)
        h = np.array([b[2] or np.nan for b in bars], float)
        l = np.array([b[3] or np.nan for b in bars], float)
        c = np.array([b[4] or np.nan for b in bars], float)
        v = np.array([b[5] or 0 for b in bars], float)
        if np.isnan(o).any() or np.isnan(h).any() or np.isnan(l).any() or np.isnan(c).any():
            continue
        ds = [b[0] for b in bars]
        n = len(bars)
        turn20 = _turnover20(c, v)
        ma5, ma10, ma20 = _ma(c, 5), _ma(c, 10), _ma(c, 20)
        atr14 = _atr(o, h, l, c, 14)
        sigs = []
        # E0 隨機進場基準（同股票池、同 2ATR 停損／4ATR 目標／20 根到期；seed 42 可重現）
        for t in range(60, n):
            if _base_ok(t, c, turn20) and not np.isnan(atr14[t]) and atr14[t] > 0 and rng.random() < 0.004:
                st = float(c[t] - 2 * atr14[t]); tg = float(c[t] + 4 * atr14[t])
                sigs.append({
                    'code': None, 'date': ds[t], 'i': t, 'strategy': 'RANDOM', 'direction': 'long',
                    'entry_ref': round(float(c[t]), 2), 'stop_ref': round(st, 2),
                    'targets': [round(tg, 2)], 'score': 0.0, 'exit_rule': 'fixed',
                    'meta': {'random': True},
                })
        sigs += signals_snr(o, h, l, c, v, ds, turn20)
        sigs += signals_jinhyung(o, h, l, c, v, ds, turn20)
        sigs += signals_turtle(o, h, l, c, v, ds, turn20)
        for s in sigs:
            s['code'] = code
            i = s['i']
            s['turn20'] = float(turn20[i]) if not np.isnan(turn20[i]) else 0.0
            s['tech'] = _tech_flags(i, o, h, c, ma5, ma10, ma20)
            s['date_idx'] = date_idx.get(s['date'])
            all_sigs.append(s)
    return all_sigs, dates, codes
