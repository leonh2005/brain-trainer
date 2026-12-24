# -*- coding: utf-8 -*-
"""日線版回測：SNR-A、金亨俊新高法、完整海龜，與日線窗口共振（W=3，測 1/5）。

用法：
  python3 run_backtest.py            # 全部實驗（E1-E7 + 共振窗口）
資料：config.DB_PATH（預設 legacy_market.db；由 Shioaji 每日更新）
"""
import csv
import json
import os
import sys

import config
import data
import engine
import signals


def build_resonance(base, dates, combo=None, window_days=3, min_count=2):
    """共振組合器：同標的、同方向、近 W 交易日內 >=min_count 個不同策略；
    今日必須有至少一個新訊號；以今日訊號（分數最高者）為進場/停損/目標。"""
    date_idx = {d: i for i, d in enumerate(dates)}
    by_code = {}
    for s in base:
        if s.get('direction', 'long') != 'long':
            continue
        by_code.setdefault(s['code'], []).append(s)
    out = []
    for code, sigs in by_code.items():
        sigs.sort(key=lambda s: (s['date_idx'], -s['score']))
        hist = []  # (date_idx, strategy, signal)
        k = 0
        while k < len(sigs):
            j = k
            while j < len(sigs) and sigs[j]['date_idx'] == sigs[k]['date_idx']:
                j += 1
            today = sigs[k:j]
            di = today[0]['date_idx']
            hist.extend((s['date_idx'], s['strategy'], s) for s in today)
            hist = [h for h in hist if h[0] >= di - window_days + 1]
            recent_strats = {h[1] for h in hist}
            ok = (len(recent_strats) >= min_count) if combo is None else combo.issubset(recent_strats)
            if ok and len(recent_strats) >= 2:
                tmpl = max(today, key=lambda s: s['score'])
                ns = dict(tmpl)
                ns['strategy'] = '+'.join(sorted(recent_strats))
                ns['res_count'] = len(recent_strats)
                ns['score'] = max(s['score'] for h in hist for s in [h[2]])
                ns['combo'] = sorted(recent_strats)
                ns['meta'] = dict(tmpl.get('meta') or {}, resonance=sorted(recent_strats))
                out.append(ns)
            k = j
    return out


def save_trades(path, trades):
    if not trades:
        return
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(trades[0].keys()))
        w.writeheader(); w.writerows(trades)


def main():
    conn = data.connect()
    print('DB:', config.DB_PATH, '| table:', config.TABLE)
    all_sigs, dates, codes = signals.generate_all(conn)
    print(f'universe {len(codes)} codes | dates {dates[0]}..{dates[-1]} ({len(dates)}) | signals {len(all_sigs)}')
    by = {}
    for s in all_sigs:
        by.setdefault(s['strategy'], []).append(s)
    print({k: len(v) for k, v in by.items()})

    experiments = {
        'E0_RANDOM': by.get('RANDOM', []),
        'E1_SNR': by.get('SNR', []),
        'E2_JINHYUNG': by.get('JINHYUNG', []),
        'E3_TURTLE': by.get('TURTLE', []),
    }
    for w in (1, 3, 5):
        experiments[f'RES_ALL_W{w}'] = build_resonance(all_sigs, dates, None, w, 2)
    combos = {
        'E4_SNR+JIN': {'SNR', 'JINHYUNG'},
        'E5_SNR+TURTLE': {'SNR', 'TURTLE'},
        'E6_JIN+TURTLE': {'JINHYUNG', 'TURTLE'},
        'E7_ALL3': {'SNR', 'JINHYUNG', 'TURTLE'},
    }
    for name, combo in combos.items():
        experiments[name] = build_resonance(all_sigs, dates, combo, 3, len(combo) + 1)

    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reports')
    os.makedirs(outdir, exist_ok=True)
    summary = {}
    for name, sigs in experiments.items():
        met, trades, eq, opens = engine.run_experiment(sigs, dates, conn)
        summary[name] = met
        save_trades(os.path.join(outdir, f'{name}_trades.csv'), trades)
        print(f"{name:<16} trades={met['trades']:>4} win={met['win_rate']}% avgR={met['avg_r']} "
              f"ret={met['total_return_pct']}% pnl={met['total_pnl']:>9,.0f} mdd={met['max_drawdown_pct']}% "
              f"pf={met['profit_factor']} hold={met['avg_hold_bars']} open={met['open_positions']}")

    json.dump(summary, open(os.path.join(outdir, 'summary.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, 'summary.md'), 'w', encoding='utf-8') as f:
        f.write('# 日線版回測摘要（SNR-A／金亨俊新高法／完整海龜）\n\n')
        f.write(f'- 資料：`{config.DB_PATH}` `{config.TABLE}`，{dates[0]}～{dates[-1]}\n')
        f.write(f'- 本金 {config.CAPITAL:,.0f}、風險 {config.RISK_PCT*100:.1f}%/筆、最多 {config.MAX_POSITIONS} 檔、'
                f'手續費 {config.FEE_RATE*100:.3f}%（最低 {config.FEE_MIN}）、證交稅 {config.TAX_RATE*100:.1f}%、滑價 {config.SLIPPAGE_TICKS} tick\n\n')
        f.write('| 實驗 | 交易數 | 勝率 | 平均 R | 總報酬 | 最大回撤 | PF | 平均持有 | 未平倉 |\n|---|---|---|---|---|---|---|---|---|\n')
        for k, m in summary.items():
            f.write(f"| {k} | {m['trades']} | {m['win_rate']}% | {m['avg_r']} | {m['total_return_pct']}% | {m['max_drawdown_pct']}% | {m['profit_factor']} | {m['avg_hold_bars']} | {m['open_positions']} |\n")
    print('reports →', outdir)


if __name__ == '__main__':
    main()
