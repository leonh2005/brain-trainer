# -*- coding: utf-8 -*-
"""個別策略明細頁（由 live_daily.py 呼叫）：今日進場、目前持倉（可展開個別進場）、今日訊號、最近出場。"""
import html as H

import config
import signal_score

SORT_JS = r"""<script>
document.querySelectorAll('table').forEach(tb => {
  const ths = [...tb.querySelectorAll('tr:first-child th')];
  if (!ths.length) return;
  ths.forEach((th, idx) => {
    th.style.cursor = 'pointer'; th.style.userSelect = 'none'; th.title = '點擊排序';
    th.addEventListener('click', () => {
      const rows = [...tb.querySelectorAll('tr')].slice(1).filter(r => r.cells.length === ths.length && !r.classList.contains('total'));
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
      const tot = tb.querySelector('tr.total');
      if (tot) tb.appendChild(tot);
    });
  });
});
</script>"""


def _lots_of(p):
    """這筆持倉的個別進場記錄；沒有 entries（舊 state）就退回彙總一筆。"""
    lots = p.get('entries') or []
    if lots:
        return lots
    return [{'date': p.get('entry_date'), 'price': p.get('entry_price'), 'shares': p.get('shares')}]


def signal_statuses(book):
    """依引擎下一交易日開盤的進場規則，標註今日訊號會怎麼處理。

    回傳 [(sig, 狀態)]：狀態為 可進場／已持倉／滿倉擋下。
    `today_signals` 已依 engine.priority_key 排好 → 依序消耗可用名額。
    引擎規則：同代號已有持倉不重複進場；持倉數 >= config.MAX_POSITIONS 時新訊號全部擋下。
    """
    held = {p['code'] for p in book.get('open_positions') or []}
    slots = max(0, config.MAX_POSITIONS - len(held))
    out = []
    for s in book.get('today_signals') or []:
        if s['code'] in held:
            out.append((s, '已持倉'))
        elif slots <= 0:
            out.append((s, '滿倉擋下'))
        else:
            out.append((s, '可進場'))
            slots -= 1
    return out


def write_detail_pages(out, labels):
    latest = out['latest_date']
    for name, b in out['books'].items():
        m = b['metrics']
        rows = []
        rows.append('<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>{H.escape(labels.get(name, name))} 模擬帳</title><style>'
                    'body{font-family:-apple-system,"Noto Sans TC",sans-serif;background:#f6f7f9;color:#1f2937;margin:0;padding:52px 20px 20px}'
                    '.wrap{max-width:1000px;margin:auto}table{width:100%;border-collapse:collapse;background:#fff;'
                    'border:1px solid #e5e7eb;border-radius:10px;font-size:.86rem;margin:10px 0 22px}'
                    'th,td{padding:7px 8px;border-bottom:1px solid #e5e7eb;text-align:left}th{background:#f0fdfa;cursor:pointer;user-select:none}'
                    'a{color:#0f766e}'
                    '.topnav{position:fixed;top:0;left:0;z-index:99;display:flex;gap:6px;flex-wrap:wrap;padding:6px 8px;background:rgba(246,247,249,.95);border-right:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;border-bottom-right-radius:10px}'
                    '.topnav a{background:#fff;border:1px solid #d1d5db;border-radius:999px;padding:3px 10px;font-size:.82rem;text-decoration:none;color:#0f766e}'
                    '.pos{color:#166534}.neg{color:#b91c1c}'
                    'h2 .hint{font-size:.78rem;font-weight:400;color:#6b7280;margin-left:8px}'
                    'details.lot summary{cursor:pointer;color:#0f766e}'
                    'details.lot .lots{font-size:.78rem;color:#374151;margin-top:4px;white-space:nowrap}'
                    'tr.total td{background:#f9fafb;font-weight:600;border-top:1px solid #d1d5db}'
                    '</style></head><body>'
                    '<div class="topnav"><a href="/">🏠 回主控台</a><a href="/paper">← 策略總覽</a></div>'
                    '<div class="wrap">'
                    f'<h1>{H.escape(labels.get(name, name))}</h1>')
        if name == 'TURTLE':
            rows.append('<p style="font-size:.85rem">🔬 對照組：<a href="/reports/spec-live-TURTLE_ORIG.html">原版海龜加碼規則（加碼後停損上移）→</a></p>')
        elif name == 'TURTLE_ORIG':
            rows.append('<p style="font-size:.85rem">← 主策略：<a href="/reports/spec-live-TURTLE.html">完整海龜（停損固定）</a></p>')
        rows.append(f"<p>最新交易日 {latest} · 權益 {config.CAPITAL*(1+m['total_return_pct']/100):,.0f} "
                    f"({m['total_return_pct']:+.2f}%) · 交易 {m['trades']} · 勝率 {m['win_rate']}% · 平均R {m['avg_r']} · "
                    f"最大回撤 {m['max_drawdown_pct']}% · PF {m['profit_factor']}</p>")

        # ── 今日進場標的（latest 開盤進場的批次）──
        entered = []
        for p in b['open_positions']:
            lots = _lots_of(p)
            for idx, lot in enumerate(lots):
                if str(lot.get('date')) == latest:
                    entered.append((p, lot, idx, len(lots)))
        rows.append(f'<h2>今日進場標的（{latest} 開盤）</h2><table>'
                    '<tr><th>代號</th><th>名稱</th><th>進場日</th><th>進場價</th><th>股數</th><th>原始策略</th><th>批次</th></tr>')
        for p, lot, idx, n in entered:
            note = f'第 {idx + 1}/{n} 批' if n > 1 else '—'
            rows.append(f"<tr><td><b>{H.escape(str(p['code']))}</b></td><td>{H.escape(str(p.get('name', '')))}</td>"
                        f"<td>{H.escape(str(lot.get('date')))}</td><td>{H.escape(str(lot.get('price')))}</td>"
                        f"<td>{lot.get('shares', 0):,}</td><td>{H.escape(str(p.get('strategy', '')))}</td><td>{note}</td></tr>")
        if not entered:
            rows.append('<tr><td colspan="7">今日無進場</td></tr>')
        rows.append('</table>')

        # ── 目前持倉（點代號展開個別進場日期與價位）──
        rows.append('<h2>目前持倉<span class="hint">點代號看個別進場日期與價位</span></h2>'
                    '<table><tr><th>代號</th><th>名稱</th><th>進場日</th><th>進場價</th><th>現價</th><th>報酬%</th><th>股數</th><th>單位</th><th>未實現</th></tr>')
        for p in b['open_positions']:
            lots = _lots_of(p)
            lots_html = '<br>'.join(
                f"{H.escape(str(x.get('date')))}　{H.escape(str(x.get('price')))} 元　{x.get('shares', 0):,} 股"
                for x in lots)
            code_cell = (f'<details class="lot"><summary><b>{H.escape(str(p["code"]))}</b></summary>'
                         f'<div class="lots">{lots_html}</div></details>')
            rows.append(f"<tr><td>{code_cell}</td><td>{H.escape(str(p.get('name','')))}</td>"
                        f"<td>{p['entry_date']}</td><td>{p['entry_price']}</td><td>{p['last']}</td><td>{p['pct']:+.2f}%</td><td>{p['shares']}</td>"
                        f"<td>{p['units']}</td><td>{p['unrealized']:+,.0f}</td></tr>")
        if not b['open_positions']:
            rows.append('<tr><td colspan="9">目前無持倉</td></tr>')
        else:
            total_un = sum(float(p.get('unrealized') or 0) for p in b['open_positions'])
            cls = 'pos' if total_un >= 0 else 'neg'
            rows.append('<tr class="total"><td>未實現合計</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td>'
                        f'<td class="{cls}">{total_un:+,.0f}</td></tr>')
        rows.append(f'</table><h2>今日訊號（{latest} 收盤後，下一交易日開盤模擬進場）<span class="hint">進場狀態依 10 檔上限／已持倉不重複規則；🟢利多（加分）／🔴利空（扣分），總分＝利多權重和−利空權重和（滑過圖示看權重）</span></h2><table><tr><th>代號</th><th>名稱</th><th>原始策略</th><th>參考價</th><th>停損</th><th>目標</th><th>利多/利空</th><th>總分</th><th>共振數</th><th>進場狀態</th></tr>')
        for s, status in signal_statuses(b):
            tg = ','.join(str(x) for x in (s.get('targets') or [])) or '—'
            icons = signal_score.icons_html(s, H.escape)
            total = '—' if s.get('total_score') is None else s['total_score']
            rows.append(f"<tr><td><b>{H.escape(str(s['code']))}</b></td><td>{H.escape(str(s.get('name','')))}</td>"
                        f"<td>{H.escape(str(s['strategy']))}</td><td>{s['entry_ref']}</td><td>{s['stop_ref']}</td><td>{tg}</td>"
                        f"<td style='font-size:.78rem'>{icons}</td><td><b>{total}</b></td><td>{s.get('res_count')}</td><td>{H.escape(status)}</td></tr>")
        if not b['today_signals']:
            rows.append('<tr><td colspan="10">今日無新訊號</td></tr>')
        rows.append('</table><h2>最近已出場（最多 60 筆）<span class="hint">點欄位標題排序</span></h2><table><tr><th>代號</th><th>名稱</th><th>進場日</th><th>進場價</th><th>出場日</th><th>出場價</th><th>原因</th><th>損益</th><th>R</th></tr>')
        for t in reversed(b.get('recent_closed') or []):
            rows.append(f"<tr><td>{H.escape(str(t['symbol']))}</td><td>{H.escape(str(t.get('name','')))}</td>"
                        f"<td>{t['entry_time']}</td><td>{t['entry_price']}</td><td>{t['exit_time']}</td><td>{t['exit_price']}</td>"
                        f"<td>{t['exit_reason']}</td><td>{t['net_pnl']:+,.0f}</td><td>{t['r_multiple']:+.2f}</td></tr>")
        rows.append('</table></div>' + SORT_JS + '</body></html>')
        open(f'/Users/steven/CCProject/reports/spec-live-{name}.html', 'w', encoding='utf-8').write('\n'.join(rows))
