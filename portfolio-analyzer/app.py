# -*- coding: utf-8 -*-
"""投資組合分析器（port 5800）—— 2026-11-29 重建版。

原本的 portfolio-analyzer 程式已不存在（command-center 仍指向 /svc/5800/），
此版提供同樣的介面：
  GET /api/data  -> {positions, metrics}  給 command-center 投資組合卡片
  GET /           -> 簡易持倉頁
資料來源：Shioaji gateway /positions（永豐實際庫存）。
"""
import json
import os
import urllib.request
from datetime import datetime

from flask import Flask, jsonify, render_template_string

app = Flask(__name__)
GATEWAY = os.environ.get('SHIOAJI_GATEWAY', 'http://127.0.0.1:5455')
NAMES_PATH = '/Volumes/1TOWC/tw-stock-data/names.json'


def load_names():
    try:
        with open(NAMES_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>投資組合分析</title>
<style>
:root{--bg:#1e2130;--card:#2a2e42;--fg:#e8eaf6;--muted:#8b91a8;--up:#f0616d;--down:#3dd68c;--line:#3a3f57}
*{box-sizing:border-box}body{margin:0;padding:24px;background:var(--bg);color:var(--fg);
font-family:-apple-system,"PingFang TC",sans-serif}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--muted);font-size:12px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:20px}
.m{background:var(--card);border-radius:10px;padding:12px}
.m .k{display:block;color:var(--muted);font-size:11px;margin-bottom:6px}
.m .v{font-size:18px;font-weight:600;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}
th,td{padding:10px 12px;text-align:right;font-size:13px;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:500;font-size:11px}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:none}
.up{color:var(--up)}.down{color:var(--down)}
.bar{height:4px;background:var(--line);border-radius:2px;overflow:hidden;margin-top:5px}
.bar i{display:block;height:100%;background:#7367f0}
</style></head><body>
<h1>投資組合分析</h1>
<div class="sub">{{ updated }} 更新 · 資料源：永豐 Shioaji</div>
<div class="grid">
  <div class="m"><span class="k">總市值</span><span class="v">{{ '{:,}'.format(total_value) }}</span></div>
  <div class="m"><span class="k">總成本</span><span class="v">{{ '{:,}'.format(total_cost) }}</span></div>
  <div class="m"><span class="k">未實現損益</span><span class="v {{ 'up' if total_pnl>=0 else 'down' }}">{{ '{:+,}'.format(total_pnl) }}</span></div>
  <div class="m"><span class="k">報酬率</span><span class="v {{ 'up' if pnl_pct>=0 else 'down' }}">{{ '%.2f'|format(pnl_pct) }}%</span></div>
  <div class="m"><span class="k">持股檔數</span><span class="v">{{ n }}</span></div>
</div>
<table><thead><tr><th>標的</th><th>股數</th><th>成本</th><th>現價</th><th>市值</th><th>損益</th><th>權重</th></tr></thead>
<tbody>
{% for p in positions %}
<tr>
  <td><a href="https://tw.stock.yahoo.com/quote/{{ p.code }}.TW" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">{{ p.name or p.code }} <span style="color:var(--muted);font-size:11px">{{ p.code }}</span></a></td>
  <td>{{ '{:,}'.format(p.quantity) }}</td>
  <td>{{ '%.2f'|format(p.cost) }}</td>
  <td>{{ '%.2f'|format(p.last_price) }}</td>
  <td>{{ '{:,}'.format(p.value) }}</td>
  <td class="{{ 'up' if p.pnl>=0 else 'down' }}">{{ '{:+,}'.format(p.pnl) }}</td>
  <td>{{ '%.1f'|format(p.weight) }}%<div class="bar"><i style="width:{{ p.weight }}%"></i></div></td>
</tr>
{% endfor %}
</tbody></table>
<a href="http://localhost:5950/" style="position:fixed;bottom:16px;right:16px;z-index:99999;background:#1f6feb;color:#fff;padding:7px 13px;border-radius:999px;text-decoration:none;font:600 12.5px -apple-system,'PingFang TC',sans-serif;box-shadow:0 3px 10px rgba(0,0,0,.3)">← 回指揮中心</a>
</body></html>"""


def fetch_positions():
    req = urllib.request.Request(f'{GATEWAY}/positions')
    with urllib.request.urlopen(req, timeout=25) as r:
        d = json.loads(r.read())
    if not d.get('ok'):
        raise RuntimeError(d.get('error', 'positions failed'))
    return d.get('data', [])


def build_payload():
    names = load_names()
    rows = fetch_positions()
    enriched = []
    total_value = total_cost = 0.0
    for r in rows:
        qty = r.get('quantity', 0) or 0
        last = r.get('last_price', 0) or 0
        cost = r.get('price', 0) or 0
        value = last * qty
        cost_val = cost * qty
        total_value += value
        total_cost += cost_val
        enriched.append({
            'code': r.get('code', ''),
            'name': r.get('name') or names.get(r.get('code', ''), ''),
            'quantity': qty,
            'cost': cost,
            'last_price': last,
            'value': round(value),
            'pnl': round(r.get('pnl') or (value - cost_val)),
            'weight': 0.0,
        })
    for p in enriched:
        p['weight'] = round(p['value'] / total_value * 100, 2) if total_value else 0
    enriched.sort(key=lambda p: -p['value'])

    total_pnl = total_value - total_cost
    pnl_pct = (total_pnl / total_cost * 100) if total_cost else 0

    positions = [{
        'ticker': (p['code'] + '.TW') if len(p['code']) == 4 else p['code'],
        'code': p['code'], 'name': p['name'],
        'weight': p['weight'], 'value_twd': p['value'], 'pnl': p['pnl'],
    } for p in enriched]

    metrics = {
        'annual_return': round(pnl_pct, 2),     # 未實現報酬率（非年化）
        'sharpe': None,
        'max_drawdown': None,
        'var_95': None,
        'total_value': round(total_value),
        'total_cost': round(total_cost),
        'total_pnl': round(total_pnl),
        'positions_count': len(enriched),
    }
    return {'positions': positions, 'metrics': metrics,
            'detail': enriched, 'updated': datetime.now().strftime('%Y-%m-%d %H:%M')}


@app.get('/api/data')
def api_data():
    try:
        # command-center 的 renderPortfolio 讀 d.data.positions → 需包一層 data
        return jsonify({'data': build_payload()})
    except Exception as e:
        return jsonify({'positions': [], 'metrics': {},
                        'error': f'{type(e).__name__}: {e}'}), 200


@app.get('/')
def index():
    try:
        d = build_payload()
        m = d['metrics']
        return render_template_string(
            PAGE, positions=d['detail'], updated=d['updated'],
            total_value=m['total_value'], total_cost=m['total_cost'],
            total_pnl=m['total_pnl'], pnl_pct=m['annual_return'],
            n=m['positions_count'])
    except Exception as e:
        return render_template_string(
            PAGE.replace('{% for p in positions %}', '{% for p in [] %}'),
            positions=[], updated='—', total_value=0, total_cost=0,
            total_pnl=0, pnl_pct=0, n=0), 200 if 'refused' not in str(e) else 200


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5800, debug=False)
