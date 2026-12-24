# -*- coding: utf-8 -*-
"""5分/60分 K 策略：VWAP Reclaim（5m）＋ SNR-B（日線價位＋60m確認，5m 尚未加第三層）。"""
import sqlite3
from datetime import datetime, timedelta
import numpy as np
import config

def _ma(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.r_[0.0, x]); out[n-1:] = (cs[n:] - cs[:-n]) / n
    return out

def _atr(o, h, l, c, n=14):
    tr = np.maximum(h-l, np.maximum(np.abs(h-np.r_[c[0], c[:-1]]), np.abs(l-np.r_[c[0], c[:-1]])))
    cs = np.cumsum(np.r_[0.0, tr]); out = np.full(len(c), np.nan); out[n:] = (cs[n+1:] - cs[1:-n]) / n
    return out

def _tick(p): return config.tick_size(p)
def _rt(p): return round(round(p/_tick(p))*_tick(p), 2)

def build(conn, daily_limit_codes=500):
    # 日線 bars
    daily = {}
    for code in [r[0] for r in conn.execute('SELECT DISTINCT code FROM minute5')][:daily_limit_codes]:
        rows = conn.execute("SELECT date,open,high,low,close,volume FROM daily_adj WHERE code=? ORDER BY date", (code,)).fetchall()
        if len(rows) >= 100:
            daily[code] = rows
    out = []
    for code, bars in daily.items():
        dates = [b[0] for b in bars]
        o = np.array([b[1] for b in bars], float); h = np.array([b[2] for b in bars], float)
        l = np.array([b[3] for b in bars], float); c = np.array([b[4] for b in bars], float)
        v = np.array([b[5] or 0 for b in bars], float)
        atr = _atr(o, h, l, c, 14); ma20 = _ma(c, 20); turn20 = _ma(c * v, 20)
        idx = {d: i for i, d in enumerate(dates)}
        # ---- minute5 依日彙總：VWAP Reclaim ----
        m5 = conn.execute("SELECT date,open,high,low,close,volume FROM minute5 WHERE code=? ORDER BY date", (code,)).fetchall()
        byday = {}
        for r in m5:
            byday.setdefault(r[0][:10], []).append(r)
        for d, bars5 in byday.items():
            i = idx.get(d)
            if i is None or i < 60 or not turn20[i] >= config.MIN_TURNOVER_20D or c[i] < config.MIN_PRICE:
                continue
            if np.isnan(atr[i]) or atr[i] <= 0 or len(bars5) < 10:
                continue
            below = False; reclaim_i = None
            cum_pv = 0.0; cum_v = 0.0; vwap_series = []
            for k, r in enumerate(bars5):
                tp = (r[2] + r[3] + r[4]) / 3.0; vol = r[5] or 0
                cum_pv += tp * vol; cum_v += vol
                vw = cum_pv / cum_v if cum_v else tp
                vwap_series.append(vw)
                if r[4] < vw * 0.999:
                    below = True
                if below and k > 0 and r[4] > vw and bars5[k-1][4] <= vwap_series[k-1]:
                    reclaim_i = k
            if reclaim_i is None:
                continue
            # 站回後不再收盤跌破 VWAP（到今天收盤）
            ok = all(r[4] >= vwap_series[k] * 0.997 for k, r in enumerate(bars5) if k >= reclaim_i)
            if not ok:
                continue
            vol_ok = sum(r[5] or 0 for r in bars5) > 0
            entry = float(c[i]); stop = float(min(r[3] for r in bars5)) - 0.2 * float(atr[i])
            if entry <= stop:
                continue
            tgt = entry + 2.0 * (entry - stop)
            score = round(min(100.0, 60 + 20 * (reclaim_i / len(bars5)) + (10 if vol_ok else 0)), 1)
            out.append({'code': code, 'date': d, 'i': i, 'strategy': 'VWAP', 'direction': 'long',
                        'entry_ref': round(entry, 2), 'stop_ref': _rt(stop), 'targets': [_rt(tgt)],
                        'score': score, 'exit_rule': 'fixed', 'date_idx': dates.index(d),
                        'turn20': float(turn20[i] or 0), 'tech': 0,
                        'meta': {'reclaim_bar': reclaim_i, 'bars': len(bars5)}})
        # ---- SNR-B：Fresh V-level + 60m 確認 ----
        m60 = conn.execute("SELECT date,open,high,low,close,volume FROM minute60 WHERE code=? ORDER BY date", (code,)).fetchall()
        m60day = {}
        for r in m60:
            # yf 60m 是 UTC；+8 後取日期
            try:
                dt = datetime.strptime(r[0][:16], '%Y-%m-%d %H:%M') + timedelta(hours=8)
            except Exception:
                continue
            m60day.setdefault(dt.strftime('%Y-%m-%d'), []).append((r[1], r[2], r[3], r[4], r[5]))
        levels = []
        pn = 3
        for k in range(pn, len(c) - pn):
            if c[k] < c[k-pn:k].min() and c[k] < c[k+1:k+pn+1].min():
                levels.append({'p': float(c[k]), 'conf': k + pn, 'state': 'FRESH', 'kind': 'V'})
            elif c[k] > c[k-pn:k].max() and c[k] > c[k+1:k+pn+1].max():
                levels.append({'p': float(c[k]), 'conf': k + pn, 'state': 'FRESH', 'kind': 'A'})
        levels.sort(key=lambda x: x['conf']); li = 0; active = []
        for t in range(60, len(c)):
            while li < len(levels) and levels[li]['conf'] <= t:
                active.append(levels[li]); li += 1
            active = [lv for lv in active if t - lv['conf'] <= 120]
            if np.isnan(atr[t]) or atr[t] <= 0 or not (c[t] >= config.MIN_PRICE and not np.isnan(turn20[t]) and turn20[t] >= config.MIN_TURNOVER_20D):
                continue
            zone = 0.15 * atr[t]; buf = 0.4 * atr[t]
            # 先更新突破角色
            for lv in active:
                if lv['kind'] == 'A' and lv['state'] in ('FRESH', 'UNFRESH') and c[t] > lv['p'] + buf:
                    lv['kind'] = 'RBS'; lv['state'] = 'FRESH'; lv['conf'] = t
                elif lv['kind'] in ('V', 'RBS') and lv['state'] in ('FRESH', 'UNFRESH') and c[t] < lv['p'] - buf:
                    lv['state'] = 'EXPIRED'
                elif lv['kind'] in ('V', 'RBS') and lv['state'] == 'FRESH' and l[t] <= lv['p'] + zone and h[t] >= lv['p'] - zone:
                    # 日線觸碰支撐；60m 確認：最後一根 60m 收紅且收在 level 上
                    b60 = m60day.get(dates[t])
                    conf = bool(b60 and b60[-1][3] > b60[-1][0] and b60[-1][3] >= lv['p']
                                and not np.isnan(ma20[t]) and c[t] > ma20[t] and c[t] >= lv['p'])
                    if conf:
                        entry = float(c[t]); stop = lv['p'] - zone - 0.2 * atr[t]
                        ares = sorted(x['p'] for x in active if x['kind'] == 'A' and x['state'] != 'EXPIRED' and x['p'] > entry)
                        if ares and entry > stop:
                            tgt = ares[0]
                            if (tgt - entry) / (entry - stop) >= config.MIN_RR:
                                raw = 20 + 20 + (15 if lv['kind'] == 'RBS' else 0) + 15 + (10 if v[t] >= 1.2 * (turn20[t] / c[t] * 20) else 0)
                                score = round(raw / 80 * 100, 1)
                                if score >= config.SNR_SCORE_SCALED_MIN:
                                    out.append({'code': code, 'date': dates[t], 'i': t, 'strategy': 'SNR_B', 'direction': 'long',
                                                'entry_ref': round(entry, 2), 'stop_ref': _rt(stop), 'targets': [_rt(tgt)],
                                                'score': score, 'exit_rule': 'fixed', 'date_idx': t,
                                                'turn20': float(turn20[t] or 0), 'tech': 0,
                                                'meta': {'level': lv['kind'], 'level_price': lv['p']}})
                    lv['state'] = 'UNFRESH'
    return out
