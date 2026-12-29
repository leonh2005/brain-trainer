# -*- coding: utf-8 -*-
"""日線版規格策略每日模擬上線：yfinance 最近日線更新 → 重跑回測 → 產生今日訊號/持倉。

輸出：
  reports/live_state.json
  ~/CCProject/reports/spec-live.html  （5950：/reports/spec-live.html）
"""
import html as H
import json
import os
import sqlite3
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine
import minute_strategies
import signal_score
import signals
from run_backtest import build_resonance

import config
import data

DB = os.path.join(HERE, 'yf_market.db')
OUT_JSON = os.path.join(HERE, 'reports', 'live_state.json')
OUT_HTML = '/Users/steven/CCProject/reports/spec-live.html'
TELEGRAM_TOKEN_FILE = os.path.expanduser('~/CCProject/.secrets/telegram_token.txt')
TELEGRAM_CHAT_ID = '7556217543'
STRATEGY_LABELS = {
    'SNR': 'SNR-A（日線）',
    'JINHYUNG': '金亨俊新高法',
    'TURTLE': '完整海龜',
    'RESONANCE_W3': '策略共振（W=3 日）',
    'VWAP': 'VWAP Reclaim（5分）',
    'SNR_B': 'SNR-B（日線＋60分）',
}


def update_recent_daily():
    """yfinance 補最近 10 天（失敗不影響既有資料）。

    台股代碼有上市(.TW)與上櫃(.TWO)兩種後綴：先用 .TW 抓，沒抓到最新交易日的
    （多半是上櫃股，Yahoo .TW 會回 no data）再用 .TWO 補抓一次。
    """
    con = None
    try:
        import yfinance as yf
        con = sqlite3.connect(DB, timeout=60)
        codes = [r[0] for r in con.execute('SELECT DISTINCT code FROM daily_adj ORDER BY code')]
        counts = {'got': 0, 'latest': 0}
        failed_batches = 0
        today = time.strftime('%Y-%m-%d')

        def fetch_batch(suffix, cs):
            """下載一批、寫入 DB；回傳 (有資料代碼 set, 有最新交易日代碼 set)。"""
            data_ok, latest_ok = set(), set()
            try:
                df = yf.download([c + suffix for c in cs], period='10d', auto_adjust=True,
                                 progress=False, group_by='ticker', threads=True, timeout=30)
            except Exception:
                return data_ok, latest_ok
            if df is None or not len(df):
                return data_ok, latest_ok
            for c in cs:
                try:
                    sub = df[c + suffix]
                    rows = []
                    for idx, r in sub.dropna(subset=['Close']).iterrows():
                        if r['Close'] and r['Close'] > 0:
                            rows.append((c, idx.strftime('%Y-%m-%d'), round(float(r['Open']), 4),
                                         round(float(r['High']), 4), round(float(r['Low']), 4),
                                         round(float(r['Close']), 4), float(r.get('Volume') or 0)))
                    if rows:
                        con.executemany('INSERT OR REPLACE INTO daily_adj VALUES (?,?,?,?,?,?,?)', rows)
                        counts['got'] += 1
                        data_ok.add(c)
                        if max(row[1] for row in rows) >= today:
                            counts['latest'] += 1
                            latest_ok.add(c)
                except Exception:
                    pass
            return data_ok, latest_ok

        for i in range(0, len(codes), 40):
            chunk = [c for c in codes[i:i + 40] if c]
            data_ok, latest_ok = fetch_batch('.TW', chunk)
            missing = [c for c in chunk if c not in latest_ok]
            if missing:
                fetch_batch('.TWO', missing)
            if i % 400 == 0:
                con.commit()
        con.commit()
        # 補漏：主批次仍被 Yahoo 限流（429）或後綴漏掉的代碼，逐檔退避重試
        stale = [r[0] for r in con.execute(
            'SELECT code, MAX(date) m FROM daily_adj GROUP BY code').fetchall()
            if (r[1] or '') < today]
        if stale:
            try:
                import catchup_stale_daily as _catchup
            except Exception:
                _catchup = None
            if _catchup is not None:
                print(f'retry stale codes: {len(stale)}', flush=True)
                for c in stale:
                    try:
                        ok, _note = _catchup.fetch_one(yf, con, c, sleep_s=1.5)
                        if ok:
                            counts['latest'] += 1
                    except Exception:
                        pass
                    time.sleep(1.5)
                con.commit()
        got, latest_day_count = counts['got'], counts['latest']
        result = {
            'status': 'complete' if latest_day_count == len(codes) and not failed_batches else 'partial',
            'codes_total': len(codes),
            'codes_with_rows': got,
            'codes_with_latest_day': latest_day_count,
            'failed_batches': failed_batches,
        }
        print(
            'update_recent_daily latest-day rows:',
            f'{latest_day_count}/{len(codes)}; recent rows {got}; failed batches {failed_batches}',
            flush=True,
        )
        return result
    except Exception as e:
        print('update_recent_daily skipped:', type(e).__name__, flush=True)
        return {
            'status': 'failed',
            'codes_total': None,
            'codes_with_rows': None,
            'codes_with_latest_day': None,
            'failed_batches': None,
        }
    finally:
        if con is not None:
            con.close()


def _pct(value):
    return '—' if value is None else f'{float(value):+.2f}%'


def build_telegram_summary(state):
    """Telegram 摘要採六策略 live_state；數字是回測模擬，不是真實成交。"""
    lines = [
        '📊 新六策略模擬摘要',
        f"資料日 {state.get('latest_date') or '—'}｜產生時間 {state.get('generated_at') or '—'}",
    ]
    update = state.get('data_update')
    if not update:
        lines.append('⚠️ 日線更新狀態未記錄')
    elif update.get('status') == 'not_requested':
        lines.append('⚠️ 本次未執行日線更新，使用資料庫既有資料')
    elif update.get('status') == 'failed':
        lines.append('⚠️ Yahoo 日線更新失敗，以下結果使用資料庫既有資料')
    elif update.get('status') == 'complete':
        lines.append(
            f"日線更新完整：今日資料 {update.get('codes_with_latest_day')}/"
            f"{update.get('codes_total')} 檔"
        )
    else:
        lines.append(
            f"⚠️ 日線更新不完整：今日資料 {update.get('codes_with_latest_day')}/"
            f"{update.get('codes_total')} 檔，近 10 日有資料 "
            f"{update.get('codes_with_rows')}/{update.get('codes_total')} 檔；部分標的可能沿用舊資料。"
        )

    books = state.get('books') or {}
    for key, label in STRATEGY_LABELS.items():
        book = books.get(key) or {}
        metrics = book.get('metrics') or {}
        lines.append(
            f"{label}｜報酬 {_pct(metrics.get('total_return_pct'))}｜交易 {metrics.get('trades', '—')}"
            f"｜勝率 {metrics.get('win_rate', '—')}%｜均R {metrics.get('avg_r', '—')}"
            f"｜持倉 {len(book.get('open_positions') or [])}｜今日訊號 {len(book.get('today_signals') or [])}"
        )
    lines.append('歷史策略回測／模擬，不是實際成交或投資建議。')
    return '\n'.join(lines)


def send_telegram_summary(text):
    """讀本機 secret 發送一次摘要；例外不回顯 URL/token。"""
    try:
        with open(TELEGRAM_TOKEN_FILE, encoding='utf-8') as f:
            token = f.read().strip()
        data = urlencode({'chat_id': TELEGRAM_CHAT_ID, 'text': text}).encode()
        req = Request(f'https://api.telegram.org/bot{token}/sendMessage', data=data)
        with urlopen(req, timeout=15) as response:
            return bool(json.loads(response.read()).get('ok'))
    except Exception as e:
        print('Telegram summary failed:', type(e).__name__, flush=True)
        return False


def main():
    update_info = {'status': 'not_requested'}
    if '--update' in sys.argv:
        update_info = update_recent_daily()
    config.DB_PATH = DB
    config.TABLE = 'daily_adj'
    conn = data.connect(DB)
    all_sigs, dates, codes = signals.generate_all(conn, 'daily_adj')
    try:
        NAMES = json.load(open('/Volumes/1TOWC/tw-stock-data/names.json', encoding='utf-8'))
    except Exception:
        NAMES = {}
    by = {}
    for s in all_sigs:
        by.setdefault(s['strategy'], []).append(s)
    try:
        msigs = minute_strategies.build(conn)
    except Exception:
        msigs = []
    bym = {}
    for s in msigs:
        bym.setdefault(s['strategy'], []).append(s)
    exps = {
        'SNR': by.get('SNR', []),
        'JINHYUNG': by.get('JINHYUNG', []),
        'TURTLE': by.get('TURTLE', []),
        'RESONANCE_W3': build_resonance(all_sigs, dates, None, 3, 2),
        'VWAP': bym.get('VWAP', []),
        'SNR_B': bym.get('SNR_B', []),
        # 對照組：同一批海龜訊號，改用原版海龜加碼規則（加碼後停損上移、單日可連續加、進場日可加）
        'TURTLE_ORIG': by.get('TURTLE', []),
    }
    latest = dates[-1]
    out = {
        'latest_date': latest,
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'data_update': update_info,
        'books': {},
    }
    bars_cache = {}
    for name, sigs in exps.items():
        met, trades, eq, opens = engine.run_experiment(
            sigs, dates, conn, turtle_mode='orig' if name == 'TURTLE_ORIG' else 'user')
        today_sigs = []
        seen = set()
        for s in sorted([x for x in sigs if x['date'] == latest], key=engine.priority_key):
            if s['code'] in seen:
                continue
            seen.add(s['code'])
            # 利多／利空因子＋加權總分（signal_score.py）；TURTLE_ORIG 是對照組不算
            sc = None
            if name != 'TURTLE_ORIG':
                bars = bars_cache.get(s['code'])
                if bars is None:
                    bars = signal_score.load_bars(conn, s['code'], latest)
                    bars_cache[s['code']] = bars
                sc = signal_score.evaluate(bars, s, s.get('res_count', 1))
            today_sigs.append({'code': s['code'], 'name': NAMES.get(s['code'], ''), 'strategy': s['strategy'], 'entry_ref': s['entry_ref'],
                               'stop_ref': s['stop_ref'], 'targets': s.get('targets'),
                               'score': s.get('score'), 'res_count': s.get('res_count', 1),
                               'total_score': sc['total'] if sc else None,
                               'score_items': sc['items'] if sc else None})
        for p in opens:
            p['name'] = NAMES.get(p['code'], '')
            p['pct'] = round((p['last'] - p['entry_price']) / p['entry_price'] * 100, 2) if p['entry_price'] else 0.0
        rc = []
        for t in trades[-60:]:
            x = {k: t.get(k) for k in ('symbol','entry_time','entry_price','exit_time','exit_price','exit_reason','net_pnl','r_multiple')}
            x['name'] = NAMES.get(t.get('symbol'), ''); rc.append(x)
        out['books'][name] = {'metrics': met, 'open_positions': opens, 'today_signals': today_sigs, 'recent_closed': rc}
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(out, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # HTML
    colors = {'SNR': '#0f766e', 'JINHYUNG': '#7c3aed', 'TURTLE': '#b45309', 'RESONANCE_W3': '#be123c', 'VWAP': '#1d4ed8', 'SNR_B': '#0e7490', 'TURTLE_ORIG': '#9a3412'}
    labels = dict(STRATEGY_LABELS, TURTLE_ORIG='完整海龜（原版加碼對照組）')
    html = [f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>規格策略模擬上線</title>
<style>body{{font-family:-apple-system,"Noto Sans TC",sans-serif;background:#f6f7f9;color:#1f2937;margin:0;padding:52px 20px 20px}}
.wrap{{max-width:1100px;margin:auto}}h1{{font-size:1.4rem;margin:0 0 4px}}.sub{{color:#6b7280;font-size:.85rem;margin-bottom:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}}
.card{{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:14px}}
.card h2{{margin:0 0 4px;font-size:1rem}}table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e5e7eb;border-radius:10px;font-size:.86rem;margin-top:14px}}
th,td{{padding:7px 8px;border-bottom:1px solid #e5e7eb;text-align:left}}th{{background:#f0fdfa}}
.big{{font-size:1.35rem;font-weight:700}}.pos{{color:#166534}}.neg{{color:#b91c1c}}a{{color:#0f766e}}.topnav{{position:fixed;top:0;left:0;z-index:99;display:flex;gap:6px;flex-wrap:wrap;padding:6px 8px;background:rgba(246,247,249,.95);border-right:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;border-bottom-right-radius:10px}}.topnav a{{background:#fff;border:1px solid #d1d5db;border-radius:999px;padding:3px 10px;font-size:.82rem;text-decoration:none;color:#0f766e}}</style></head><body><div class="topnav"><a href="/">🏠 回主控台</a><a href="/reports/spec-live.html">↻ 重新整理</a><a href="/paper-old">舊四本帳</a></div><div class="wrap">
<h1>📈 規格策略模擬上線（日線版）</h1>
<div class="sub">資料：yfinance 還原日線（2015 起）· 最新交易日 {latest} · 產生時間 {out['generated_at']}</div>
<div class="grid">''']
    for name in ('SNR', 'JINHYUNG', 'TURTLE', 'RESONANCE_W3', 'VWAP', 'SNR_B'):
        b = out['books'][name]; m = b['metrics']
        ret = m['total_return_pct']
        cls = 'pos' if ret >= 0 else 'neg'
        html.append(f'''<div class="card" style="border-top:4px solid {colors[name]}">
<h2><a href="/reports/spec-live-{name}.html" style="color:inherit;text-decoration:none">{labels[name]} ↗</a></h2>
<div class="big {cls}">{ret:+.2f}%</div>
<div class="sub">權益 {config.CAPITAL*(1+ret/100):,.0f} · 交易 {m['trades']} 筆 · 勝率 {m['win_rate']}% · 平均R {m['avg_r']}</div>
<div>持倉 {m['open_positions']} 檔 · 最大回撤 {m['max_drawdown_pct']}% · PF {m['profit_factor']}</div>
<div>未實現 {m['open_unrealized']:+,.0f} 元</div></div>''')
    import live_detail
    c = out['books']['TURTLE_ORIG']['metrics']
    html.append(f'</div><p class="sub" style="margin-top:10px">🔬 對照組（原始海龜加碼規則：加碼後停損上移）→ '
                f'<a href="/reports/spec-live-TURTLE_ORIG.html">完整海龜（原版加碼對照組）</a>：'
                f'報酬 {c["total_return_pct"]:+.2f}% · 交易 {c["trades"]} · 勝率 {c["win_rate"]}% · 平均R {c["avg_r"]} · '
                f'最大回撤 {c["max_drawdown_pct"]}% · PF {c["profit_factor"]}</p>')
    html.append(f'<h2 style="margin:22px 0 0;font-size:1.05rem">今日新訊號（{latest} 收盤後，次一交易日開盤模擬進場）</h2>')
    html.append('<table><tr><th>策略</th><th>標的</th><th>訊號策略</th><th>參考價</th><th>停損</th><th>目標</th><th>利多/利空</th><th>總分</th><th>共振數</th><th>進場狀態</th></tr>')
    for name in ('SNR', 'JINHYUNG', 'TURTLE', 'RESONANCE_W3', 'VWAP', 'SNR_B'):
        for s, status in live_detail.signal_statuses(out['books'][name]):
            tg = ','.join(str(x) for x in (s.get('targets') or [])) or '—'
            icons = signal_score.icons_html(s, H.escape)
            total = '—' if s.get('total_score') is None else s['total_score']
            html.append(f"<tr><td>{labels[name]}</td><td><a href='/reports/spec-live-{name}.html'><b>{s['code']} {s.get('name','')}</b></a></td><td>{s['strategy']}</td><td>{s['entry_ref']}</td><td>{s['stop_ref']}</td><td>{tg}</td><td style='font-size:.78rem'>{icons}</td><td><b>{total}</b></td><td>{s['res_count']}</td><td>{status}</td></tr>")
    html.append('</table>')
    html.append('<p style="font-size:.78rem;color:#6b7280;margin:-8px 0 4px">🟢 利多（加分）／🔴 利空（扣分）：依合理性給權重（滑過看權重）；總分＝利多權重和 − 利空權重和。</p>')
    html.append('<h2 style="margin:22px 0 0;font-size:1.05rem">目前持倉</h2><table><tr><th>策略</th><th>標的</th><th>進場日</th><th>進場價</th><th>現價</th><th>報酬%</th><th>股數</th><th>未實現</th></tr>')
    for name in ('SNR', 'JINHYUNG', 'TURTLE', 'RESONANCE_W3', 'VWAP', 'SNR_B'):
        for p in out['books'][name]['open_positions']:
            html.append(f"<tr><td>{labels[name]}</td><td><b>{p['code']} {p.get('name','')}</b></td><td>{p['entry_date']}</td><td>{p['entry_price']}</td><td>{p['last']}</td><td>{p['pct']:+.2f}%</td><td>{p['shares']}</td><td>{p['unrealized']:+,.0f}</td></tr>")
    html.append('</table><p style="font-size:.8rem;color:#6b7280;margin-top:16px">⚠️ 模擬帳，不構成投資建議。回測顯示只有完整海龜（與海龜共振）明顯優於隨機基準；SNR-A 與金亨俊單獨尚未證明 alpha。</p>')
    import live_detail
    html.append(live_detail.SORT_JS + '</div></body></html>')
    open(OUT_HTML, 'w', encoding='utf-8').write('\n'.join(html))
    live_detail.write_detail_pages(out, labels)
    if '--notify' in sys.argv:
        sent = send_telegram_summary(build_telegram_summary(out))
        print('Telegram summary:', 'sent' if sent else 'failed', flush=True)
    print('latest', latest, '| books:', {k: (v['metrics']['total_return_pct'], v['metrics']['open_positions'], len(v['today_signals'])) for k, v in out['books'].items()})
    print('wrote', OUT_JSON, OUT_HTML)


if __name__ == '__main__':
    main()
