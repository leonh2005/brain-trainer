# -*- coding: utf-8 -*-
"""個別策略明細頁（由 live_daily.py 呼叫）：目前持倉、今日訊號、最近出場（含中文名稱）。"""
import html as H

import config

SORT_JS = """<script>
document.querySelectorAll('table').forEach(tb => {
  const ths = [...tb.querySelectorAll('tr:first-child th')];
  if (!ths.length) return;
  ths.forEach((th, idx) => {
    th.style.cursor = 'pointer'; th.style.userSelect = 'none'; th.title = '點擊排序';
    th.addEventListener('click', () => {
      const rows = [...tb.querySelectorAll('tr')].slice(1).filter(r => r.cells.length === ths.length);
      if (!rows.length) return;
      const dir = th.dataset.dir === 'asc' ? -1 : 1;
      ths.forEach(h => { delete h.dataset.dir; h.textContent = h.textContent.replace(/ [▲▼]$/, ''); });
      th.dataset.dir = dir === 1 ? 'asc' : 'desc';
      th.textContent += dir === 1 ? ' ▲' : ' ▼';
      const num = v => { const x = v.replace(/,/g,'').replace(/[%+元\s]/g,''); return x !== '' && !isNaN(x) ? parseFloat(x) : null; };
      rows.sort((a, b) => {
        const x = a.cells[idx].innerText.trim(), y = b.cells[idx].innerText.trim();
        const nx = num(x), ny = num(y);
        if (nx !== null && ny !== null) return (nx - ny) * dir;
        return x.localeCompare(y, 'zh-Hant') * dir;
      });
      rows.forEach(r => tb.appendChild(r));
    });
  });
});
</script>"""


def write_detail_pages(out, labels):
    for name, b in out['books'].items():
        m = b['metrics']
        rows = []
        rows.append('<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>{H.escape(labels.get(name, name))} 模擬帳</title><style>'
                    'body{font-family:-apple-system,"Noto Sans TC",sans-serif;background:#f6f7f9;color:#1f2937;margin:0;padding:20px}'
                    '.wrap{max-width:1000px;margin:auto}table{width:100%;border-collapse:collapse;background:#fff;'
                    'border:1px solid #e5e7eb;border-radius:10px;font-size:.86rem;margin:10px 0 22px}'
                    'th,td{padding:7px 8px;border-bottom:1px solid #e5e7eb;text-align:left}th{background:#f0fdfa;cursor:pointer;user-select:none}'
                    'a{color:#0f766e}</style></head><body><div class="wrap">'
                    '<p><a href="/paper">← 回 /paper 總覽</a></p>'
                    f'<h1>{H.escape(labels.get(name, name))}</h1>')
        rows.append(f"<p>最新交易日 {out['latest_date']} · 權益 {config.CAPITAL*(1+m['total_return_pct']/100):,.0f} "
                    f"({m['total_return_pct']:+.2f}%) · 交易 {m['trades']} · 勝率 {m['win_rate']}% · 平均R {m['avg_r']} · "
                    f"最大回撤 {m['max_drawdown_pct']}% · PF {m['profit_factor']}</p>")
        rows.append('<h2>目前持倉</h2><table><tr><th>代號</th><th>名稱</th><th>進場日</th><th>進場價</th><th>現價</th><th>報酬%</th><th>股數</th><th>單位</th><th>未實現</th></tr>')
        for p in b['open_positions']:
            rows.append(f"<tr><td><b>{H.escape(str(p['code']))}</b></td><td>{H.escape(str(p.get('name','')))}</td>"
                        f"<td>{p['entry_date']}</td><td>{p['entry_price']}</td><td>{p['last']}</td><td>{p['pct']:+.2f}%</td><td>{p['shares']}</td>"
                        f"<td>{p['units']}</td><td>{p['unrealized']:+,.0f}</td></tr>")
        if not b['open_positions']:
            rows.append('<tr><td colspan="9">目前無持倉</td></tr>')
        rows.append(f'</table><h2>今日訊號（{out["latest_date"]} 收盤後，下一交易日開盤模擬進場）</h2><table><tr><th>代號</th><th>名稱</th><th>原始策略</th><th>參考價</th><th>停損</th><th>目標</th><th>分數</th><th>共振數</th></tr>')
        for s in b['today_signals']:
            tg = ','.join(str(x) for x in (s.get('targets') or [])) or '—'
            rows.append(f"<tr><td><b>{H.escape(str(s['code']))}</b></td><td>{H.escape(str(s.get('name','')))}</td>"
                        f"<td>{H.escape(str(s['strategy']))}</td><td>{s['entry_ref']}</td><td>{s['stop_ref']}</td><td>{tg}</td>"
                        f"<td>{s.get('score')}</td><td>{s.get('res_count')}</td></tr>")
        if not b['today_signals']:
            rows.append('<tr><td colspan="8">今日無新訊號</td></tr>')
        rows.append('</table><h2>最近已出場（最多 60 筆）</h2><table><tr><th>代號</th><th>名稱</th><th>進場日</th><th>進場價</th><th>出場日</th><th>出場價</th><th>原因</th><th>損益</th><th>R</th></tr>')
        for t in reversed(b.get('recent_closed') or []):
            rows.append(f"<tr><td>{H.escape(str(t['symbol']))}</td><td>{H.escape(str(t.get('name','')))}</td>"
                        f"<td>{t['entry_time']}</td><td>{t['entry_price']}</td><td>{t['exit_time']}</td><td>{t['exit_price']}</td>"
                        f"<td>{t['exit_reason']}</td><td>{t['net_pnl']:+,.0f}</td><td>{t['r_multiple']:+.2f}</td></tr>")
        rows.append('</table></div>' + SORT_JS + '</body></html>')
        open(f'/Users/steven/CCProject/reports/spec-live-{name}.html', 'w', encoding='utf-8').write('\n'.join(rows))
