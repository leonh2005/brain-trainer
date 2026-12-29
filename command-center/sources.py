"""各服務資料源讀取器 — 全部唯讀，絕不寫入既有服務的任何資料"""
import json
import os
import re
import sqlite3
import time
import urllib.request
from datetime import date, datetime, timedelta

import bt0050
import disposition_predict as disp_predict
import support as support_mod

CC = '/Users/steven/CCProject'

# 隔日沖進場停損設定，作為 R 倍數的 1R 基準
SWING_STOP_PCT = 0.02
# 費率與 telebot/check_swing_track.py 一致（net_pnl 就是用這組費率算出來的）
FEE_RATE = 0.001425
TAX_RATE = 0.003

# ── 共用工具 ─────────────────────────────────────

_cache: dict = {}

def _proxy(url: str, timeout: int = 10, ttl: int = 30):
    """GET 既有服務 API，帶記憶體快取（TTL 秒）"""
    now = time.time()
    hit = _cache.get(url)
    if hit and now - hit[0] < ttl:
        return hit[1]
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = json.loads(r.read())
    _cache[url] = (now, data)
    return data


def _read_json(path: str):
    with open(path) as f:
        return json.load(f)


def _ro_db(path: str):
    return sqlite3.connect(f'file:{path}?mode=ro', uri=True)


def _mtime(path: str) -> str:
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d %H:%M')
    except OSError:
        return ''


def _ago(sec: float) -> str:
    """把『幾秒前』轉成中文相對時間。"""
    sec = max(sec, 0)
    if sec < 60:
        return '剛剛'
    if sec < 3600:
        return f'{int(sec // 60)} 分前'
    if sec < 86400:
        return f'{int(sec // 3600)} 小時前'
    return f'{int(sec // 86400)} 天前'


def _wrap(fn):
    """統一回傳 {ok, data|error, updated}；失敗時非同步叫 CC 自動修復。"""
    def inner(*a, **kw):
        try:
            data, updated = fn(*a, **kw)
            return {'ok': True, 'data': data, 'updated': updated}
        except Exception as e:
            import traceback
            err = f'{type(e).__name__}: {e}'
            try:
                import autofix
                autofix.report(f'cc_signal:{fn.__name__}', err + '\n' + traceback.format_exc()[-900:])
            except Exception:
                pass
            return {'ok': False, 'error': err, 'updated': ''}
    return inner


# ── 訊號牆 ───────────────────────────────────────

def _stock_sector(code: str) -> str:
    """股票產業別，快取共用 screener.py / daytrade_alert.py 同一份 /tmp 快取檔（未快取過才補打 FinMind）"""
    if not code:
        return ''
    cache_path = f'/tmp/stock_sector_{code}.json'
    if os.path.exists(cache_path):
        try:
            return _read_json(cache_path).get('industry', '')
        except Exception:
            pass
    try:
        token = open(os.path.expanduser('~/CCProject/.secrets/finmind_token.txt')).read().strip()
        with urllib.request.urlopen(
            'https://api.finmindtrade.com/api/v4/data?' +
            f'dataset=TaiwanStockInfo&data_id={code}&token={token}', timeout=10,
        ) as resp:
            body = json.loads(resp.read())
        if body.get('status') != 200:
            return ''  # 額度限制/錯誤，不快取，下次再試
        rows = body.get('data', [])
        industry = rows[0].get('industry_category', '') if rows else ''
        with open(cache_path, 'w') as f:
            json.dump({'industry': industry}, f, ensure_ascii=False)
        return industry
    except Exception:
        return ''


# TWSE「XX類指數」名稱 → 對應的 FinMind industry_category（含同義/新舊寫法別名）
# FinMind 分類與 TWSE 類股指數不是同一套命名規則（例如「水泥工業」vs「水泥類指數」），
# 不能用字串規則互轉，只能建對照表
_TWSE_INDEX_TO_FINMIND_SECTORS = {
    '水泥類指數': ['水泥工業'],
    '食品類指數': ['食品工業'],
    '塑膠類指數': ['塑膠工業'],
    '紡織纖維類指數': ['紡織纖維'],
    '電機機械類指數': ['電機機械'],
    '電器電纜類指數': ['電器電纜'],
    '化學生技醫療類指數': ['化學生技醫療'],
    '化學類指數': ['化學工業'],
    '生技醫療類指數': ['生技醫療業'],
    '玻璃陶瓷類指數': ['玻璃陶瓷'],
    '造紙類指數': ['造紙工業'],
    '鋼鐵類指數': ['鋼鐵工業'],
    '橡膠類指數': ['橡膠工業'],
    '汽車類指數': ['汽車工業'],
    '電子工業類指數': ['電子工業'],
    '半導體類指數': ['半導體業'],
    '電腦及週邊設備類指數': ['電腦及週邊設備業'],
    '光電類指數': ['光電業'],
    '通信網路類指數': ['通信網路業'],
    '電子零組件類指數': ['電子零組件業'],
    '電子通路類指數': ['電子通路業'],
    '資訊服務類指數': ['資訊服務業'],
    '其他電子類指數': ['其他電子業', '其他電子類'],
    '建材營造類指數': ['建材營造'],
    '航運類指數': ['航運業'],
    '觀光餐旅類指數': ['觀光餐旅', '觀光事業'],
    '金融保險類指數': ['金融保險', '金融業'],
    '貿易百貨類指數': ['貿易百貨'],
    '油電燃氣類指數': ['油電燃氣業'],
    '綠能環保類指數': ['綠能環保', '綠能環保類'],
    '數位雲端類指數': ['數位雲端', '數位雲端類'],
    '運動休閒類指數': ['運動休閒', '運動休閒類'],
    '居家生活類指數': ['居家生活', '居家生活類'],
    '其他類指數': ['其他'],
}


_twse_idx_cache: dict = {}  # {date_str: (pcts_dict, cached_at)}；收盤前的空表只快取 30 秒，避免整小時顯示「方向未知」


def _twse_index_pcts_for_date(date_str: str) -> dict:
    """TWSE 某交易日的大盤（'大盤' key）+ 全部類股指數漲跌 %，key 用 FinMind industry_category 命名（date_str: YYYYMMDD）"""
    now = time.time()
    hit = _twse_idx_cache.get(date_str)
    if hit and now - hit[1] < (3600 if hit[0] else 30):
        return hit[0]

    url = f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={date_str}&type=IND&response=json'
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            d = json.loads(resp.read())
        rows = (d.get('tables') or [{}])[0].get('data') or []
    except Exception:
        return hit[0] if hit else {}

    out = {}
    for r in rows:
        name = r[0]
        try:
            pct = float(str(r[4]).replace(',', ''))
        except (ValueError, IndexError):
            continue
        if name == '發行量加權股價指數':
            out['大盤'] = pct
        for sector in _TWSE_INDEX_TO_FINMIND_SECTORS.get(name, []):
            out[sector] = pct
    _twse_idx_cache[date_str] = (out, now)
    return out


def _dir_match(stock_pct, ref_pct):
    """股票漲跌方向是否與參照值（大盤/族群指數）同向；資料不足回 None"""
    if stock_pct is None or ref_pct is None or stock_pct == 0 or ref_pct == 0:
        return None
    return (stock_pct > 0) == (ref_pct > 0)


def _price_streak(code: str):
    """連漲跌天數：正數=連漲、負數=連跌、0=平盤、None=資料不足（走 shioaji-gateway 日K，邏輯同 chip-tracker/db.py price_streak）"""
    try:
        d = _proxy(f'http://localhost:5455/daily_ohlcv?code={code}&days=15', ttl=3600)
        bars = d.get('bars') or []
    except Exception:
        return None
    today_str = datetime.now().strftime('%Y-%m-%d')
    if bars and bars[-1].get('date') == today_str:
        bars = bars[:-1]  # 今天尚未收盤，不列入連漲跌計算（盤中價會反轉，盤前更可能是 gateway 補的假K）
    closes = [b['close'] for b in bars if b.get('close') is not None]  # 舊到新
    if len(closes) < 2:
        return None
    chg_pcts = []  # 新到舊
    for i in range(len(closes) - 1, 0, -1):
        prev, cur = closes[i - 1], closes[i]
        if prev:
            chg_pcts.append((cur - prev) / prev * 100)
    if not chg_pcts or chg_pcts[0] == 0:
        return 0
    up = chg_pcts[0] > 0
    count = 0
    for v in chg_pcts:
        if v == 0 or (v > 0) != up:
            break
        count += 1
    return count if up else -count


_support_cache: dict = {}


def _support_levels(code: str):
    """算支撐位＋回傳近90天日K供畫圖，5分鐘記憶體快取（避免同一股票被多張卡片重複打 gateway）"""
    now = time.time()
    hit = _support_cache.get(code)
    if hit and now - hit[0] < 300:
        return hit[1]
    d = _proxy(f'http://localhost:5455/daily_ohlcv?code={code}&days=250', ttl=3600)
    bars = d.get('bars') or []
    today_str = datetime.now().strftime('%Y-%m-%d')
    if bars and bars[-1].get('date') == today_str:
        bars = bars[:-1]
    levels = support_mod.analyze_support(bars)
    result = (levels, bars[-90:])
    _support_cache[code] = (now, result)
    return result


@_wrap
def support(code: str):
    levels, chart_bars = _support_levels(code)
    return {'code': code, 'levels': levels, 'bars': chart_bars}, datetime.now().strftime('%Y-%m-%d %H:%M')


def _enrich_track_results(results: list, checked_at: str) -> list:
    """比對結果每檔標的補上：漲跌%、族群、同/逆大盤、同/逆族群（用比對當天的 TWSE 收盤指數）
    telebot/check_sector_direction.py 每天 14:10 會把這些欄位直接寫進 track json，
    寫過的話這裡直接沿用存檔，不用每次即時打 TWSE/FinMind"""
    if not checked_at or not results:
        return results
    if all('mkt_dir_match' in r for r in results):
        return results
    idx = _twse_index_pcts_for_date(checked_at[:10].replace('-', ''))
    mkt_pct = idx.get('大盤')
    for r in results:
        baseline, check_price = r.get('baseline'), r.get('check_price')
        pct = (check_price - baseline) / baseline * 100 if baseline and check_price is not None else None
        r['pct'] = pct
        sector = _stock_sector(r.get('code', ''))
        r['sector'] = sector
        r['mkt_dir_match'] = _dir_match(pct, mkt_pct)
        r['sector_dir_match'] = _dir_match(pct, idx.get(sector))
    return results


@_wrap
def daytrade():
    p = f'{CC}/telebot/data/daytrade_candidates.json'
    d = _read_json(p)
    if isinstance(d, dict):
        candidates = d.get('candidates', [])
        short_candidates = d.get('short_candidates', [])
    elif isinstance(d, list):
        candidates = d
        short_candidates = []
    else:
        candidates = []
        short_candidates = []
    for c in candidates:
        c.setdefault('side', 'long')
        c['sector'] = _stock_sector(c.get('code', ''))
        c['streak'] = _price_streak(c.get('code', ''))
    for c in short_candidates:
        c.setdefault('side', 'short')
        c['sector'] = _stock_sector(c.get('code', ''))
        c['streak'] = _price_streak(c.get('code', ''))
    out = {'candidates': candidates, 'short_candidates': short_candidates}
    track_path = f'{CC}/telebot/data/daytrade_track.json'
    if os.path.exists(track_path):
        with open(track_path, encoding='utf-8') as f:
            track = json.load(f)
        checked_dates = sorted(dt for dt, v in track.items() if v.get('checked'))
        if checked_dates:
            latest_date = checked_dates[-1]
            entry = track[latest_date]
            checked_at = entry.get('checked_at')
            results = _enrich_track_results(entry.get('track_results', []), checked_at)
            for r in results:
                if 'win' not in r and 'up' in r:
                    r['win'] = (not r['up']) if r.get('side') == 'short' else r['up']
            out['track'] = {
                'date': latest_date, 'checked_at': checked_at,
                'results': results,
            }
    return out, _mtime(p)


SWING_DAILY_BUDGET = 1_000_000  # 隔日沖每日投入總額，平均分配到當天所有候選標的

SCREENER_OUT = '/Volumes/1TOWC/tw-stock-data/screener_output.json'
PAPER_STATE_FMT = '/Volumes/1TOWC/tw-stock-data/paper_state_{}.json'
PAPER_BOOKS = {
    'breakout_20': '突破 20 日高',
    'new_high_250': '52 週新高',
    'yin_after_high': '新高後陰線',
    'resonance': '策略共振 10日窗',
}
SPEC_LIVE_STATE = f'{CC}/tw-spec-backtest/reports/live_state.json'
SPEC_PAPER_BOOKS = {
    'SNR': 'SNR-A（日線）',
    'JINHYUNG': '金亨俊新高法',
    'TURTLE': '完整海龜',
    'RESONANCE_W3': '策略共振（W=3 日）',
    'VWAP': 'VWAP Reclaim（5分）',
    'SNR_B': 'SNR-B（日線＋60分）',
}


def _screener_group(strategy: str):
    """讀波段篩選器輸出，取出指定策略的當日標的。"""
    try:
        d = _read_json(SCREENER_OUT)
    except Exception:
        return {'date': None, 'results': []}
    rows = [r for r in d if r.get('strategy') == strategy] if isinstance(d, list) else []
    for r in rows:
        r.setdefault('name', '')
        r['sector'] = _stock_sector(r.get('code', ''))
    return {'date': rows[0].get('date') if rows else None, 'results': rows}


@_wrap
def breakout20():
    return _screener_group('breakout_20'), _mtime(SCREENER_OUT)


@_wrap
def newhigh250():
    return _screener_group('new_high_250'), _mtime(SCREENER_OUT)


@_wrap
def yin_after_high():
    return _screener_group('yin_after_high'), _mtime(SCREENER_OUT)


BAND_STRATEGY_LABELS = {
    'breakout_20': '突破 20 日高',
    'new_high_250': '52 週新高',
    'yin_after_high': '新高後陰線',
    'resonance': '策略共振 10日窗',
}


def _paper_enrich(d: dict) -> dict:
    """補齊詳細頁用的衍生欄位：市值、未實現損益、停損～目標進度、R 倍數。"""
    pos = d.get('positions') or []
    total_risk = 0.0
    for p in pos:
        last, entry = p.get('last_close') or 0, p.get('entry') or 0
        stop, target = p.get('stop') or 0, p.get('target') or 0
        shares = p.get('shares') or 0
        p['market_value'] = round(last * shares)
        p['upl'] = round((last - entry) * shares)
        p['unrealized_pct'] = round((last - entry) / entry * 100, 2) if entry else 0.0
        p['strategy_label'] = BAND_STRATEGY_LABELS.get(p.get('strategy'), p.get('strategy') or '')
        span = target - stop
        if span > 0:
            ep = round((entry - stop) / span * 100, 1)
            lp = round(min(100, max(0, (last - stop) / span * 100)), 1)
            p['entry_pos'], p['last_pos'] = ep, lp
            p['bar_lo'], p['bar_hi'] = min(ep, lp), max(ep, lp)
            p['bar_up'] = last >= entry
        if last:
            p['dist_stop_pct'] = round((last - stop) / last * 100, 1)
            p['dist_target_pct'] = round((target - last) / last * 100, 1)
        risk = entry - stop
        p['r_multiple'] = round((last - entry) / risk, 2) if risk > 0 else None
        total_risk += risk * shares
    for t in d.get('closed') or []:
        t['strategy_label'] = BAND_STRATEGY_LABELS.get(t.get('strategy'), t.get('strategy') or '')
    for p in d.get('pending') or []:
        p['strategy_label'] = BAND_STRATEGY_LABELS.get(p.get('strategy'), p.get('strategy') or '')
    d['unrealized_total'] = round(sum(p['upl'] for p in pos))
    d['market_value_total'] = round(sum(p['market_value'] for p in pos))
    d['closed_total'] = round(sum(t.get('pnl') or 0 for t in (d.get('closed') or [])))
    d['float_r'] = round(d['unrealized_total'] / total_risk, 2) if total_risk else None
    return d


def _paper_stats(d: dict) -> dict:
    """已出場交易統計：勝率、平均 R、累計損益（驗證策略有用與否的核心指標）。"""
    closed = d.get('closed') or []
    wins = [t for t in closed if (t.get('pnl') or 0) > 0]
    return {
        'closed': len(closed),
        'win_rate': round(len(wins) / len(closed) * 100, 1) if closed else None,
        'avg_r': round(sum(t.get('r') or 0 for t in closed) / len(closed), 2) if closed else None,
        'pnl_total': round(sum(t.get('pnl') or 0 for t in closed)),
    }


def _paper_book(book: str, d: dict) -> dict:
    d = _paper_enrich(d)
    d['book'] = book
    d['label'] = PAPER_BOOKS[book]
    d['stats'] = _paper_stats(d)
    return d


@_wrap
def paper():
    """四本獨立模擬帳（paper_trade.py 寫的 state，每日 14:31 更新）。"""
    books = [_paper_book(b, _read_json(PAPER_STATE_FMT.format(b))) for b in PAPER_BOOKS]
    updated = max((b.get('updated') or '') for b in books) or None
    return {'books': books, 'updated': updated}, _mtime(PAPER_STATE_FMT.format('breakout_20'))


@_wrap
def paper_live():
    """即時報價版四本帳：用 Shioaji snapshot 當下價重算未實現損益，不寫回 state。"""
    raw = {b: _read_json(PAPER_STATE_FMT.format(b)) for b in PAPER_BOOKS}
    codes = sorted({p['code'] for d in raw.values() for p in (d.get('positions') or [])})
    if codes:
        resp = _proxy(f'http://localhost:5455/snapshot?codes={",".join(codes)}', ttl=0)
        if not resp.get('ok'):
            raise RuntimeError(resp.get('error', 'gateway error'))
        quotes = resp.get('data') or {}
        for d in raw.values():
            for p in d.get('positions') or []:
                px = (quotes.get(p['code']) or {}).get('close')
                if px and px > 0:
                    p['last_close'] = px
    books = []
    for b, d in raw.items():
        d = _paper_book(b, d)
        d['equity'] = round((d.get('cash') or 0) + d['market_value_total'])
        d['return_pct'] = round((d['equity'] / (d.get('capital') or 1) - 1) * 100, 2)
        books.append(d)
    now = datetime.now().strftime('%H:%M:%S')
    return {'books': books, 'updated': now}, now


@_wrap
def spec_paper():
    """首頁波段卡片：使用新六策略的 live_daily 模擬結果。"""
    state = _read_json(SPEC_LIVE_STATE)
    raw_books = state.get('books')
    if not isinstance(raw_books, dict):
        raise ValueError('live_state.json 缺少 books')

    books = []
    for key, label in SPEC_PAPER_BOOKS.items():
        raw = raw_books.get(key)
        if not isinstance(raw, dict) or not isinstance(raw.get('metrics'), dict):
            raise ValueError(f'live_state.json 缺少策略 {key}')
        metrics = raw['metrics']
        books.append({
            'book': key,
            'label': label,
            'return_pct': metrics.get('total_return_pct'),
            'trades': metrics.get('trades'),
            'win_rate': metrics.get('win_rate'),
            'avg_r': metrics.get('avg_r'),
            'max_drawdown_pct': metrics.get('max_drawdown_pct'),
            'open_positions': len(raw.get('open_positions') or []),
            'today_signals': len(raw.get('today_signals') or []),
        })

    return {
        'latest_date': state.get('latest_date'),
        'generated_at': state.get('generated_at'),
        'data_update': state.get('data_update'),
        'books': books,
    }, _mtime(SPEC_LIVE_STATE)


@_wrap
def resonance():
    """策略共振：同一天同時符合 2 個以上波段策略的標的。"""
    try:
        d = _read_json(SCREENER_OUT)
    except Exception:
        return {'date': None, 'results': []}, ''
    rows = d if isinstance(d, list) else []
    by_code = {}
    for r in rows:
        by_code.setdefault(r.get('code', ''), []).append(r)
    out = []
    for code, lst in by_code.items():
        if len(lst) < 2:
            continue
        base = lst[0]
        out.append({
            'code': code,
            'name': base.get('name', ''),
            'close': base.get('close'),
            'stop': base.get('stop'),
            'target': base.get('target'),
            'strategies': [x.get('strategy') for x in lst],
            'count': len(lst),
            'sector': _stock_sector(code),
        })
    out.sort(key=lambda x: (-x['count'], x['code']))
    return {'date': rows[0].get('date') if rows else None, 'results': out}, _mtime(SCREENER_OUT)


@_wrap
def swing():
    p = f'{CC}/telebot/data/swing_candidates.json'
    d = _read_json(p)
    results = d.get('results', [])
    budget_per = SWING_DAILY_BUDGET / len(results) if results else 0
    for r in results:
        r['sector'] = _stock_sector(r.get('code', ''))
        r['streak'] = _price_streak(r.get('code', ''))
        if r.get('close'):
            r['buy_shares'] = int(budget_per // r['close'])
            r['buy_amount'] = r['buy_shares'] * r['close']
    track_path = f'{CC}/telebot/data/swing_track.json'
    if os.path.exists(track_path):
        with open(track_path, encoding='utf-8') as f:
            track = json.load(f)
        checked_dates = sorted(dt for dt, v in track.items() if v.get('checked'))
        if checked_dates:
            latest = track[checked_dates[-1]]
            checked_at = latest.get('checked_at')
            d['track'] = {
                'date': checked_dates[-1], 'checked_at': checked_at,
                'results': _enrich_track_results(latest.get('track_results', []), checked_at),
            }
    near_miss_path = f'{CC}/telebot/data/near_miss_detail.json'
    if os.path.exists(near_miss_path):
        with open(near_miss_path, encoding='utf-8') as f:
            near_miss_log = json.load(f)
        today = date.today().isoformat()
        d['near_miss'] = near_miss_log.get(today, [])
    return d, d.get('date', _mtime(p))


@_wrap
def pullback():
    p = f'{CC}/telebot/data/pullback_candidates.json'
    d = _read_json(p)
    results = d.get('results', [])
    for r in results:
        r['sector'] = _stock_sector(r.get('code', ''))
        r['streak'] = _price_streak(r.get('code', ''))
    return d, d.get('date', _mtime(p))


@_wrap
def vshape():
    """V 型反轉（做多）與倒 V（做空）目前階段，讀 finmind/.local/vshape_state.json。

    intraday_monitor 每分鐘寫一次；收盤後檔案停留在最後狀態，靠 updated 判斷是否過期。
    """
    p = f'{CC}/finmind/.local/vshape_state.json'
    try:
        d = _read_json(p)
    except Exception:
        return {'rows': [], 'updated': None, 'stale': True}, None

    rows = []
    for code, e in (d.get('items') or {}).items():
        long_side = e.get('long') or {}
        short_side = e.get('short') or {}
        long_st = long_side.get('stage', 'idle')
        short_st = short_side.get('stage', 'idle')
        if long_st == 'idle' and short_st == 'idle':
            continue
        pushed = {**short_side.get('pushed', {}), **long_side.get('pushed', {})}
        rows.append({
            'code': code,
            'name': e.get('name') or code,
            'long': long_st,
            'short': short_st,
            'times': ' '.join(f'{k} {v}' for k, v in sorted(pushed.items())),
        })
    updated = d.get('updated')
    upd_date = d.get('date')
    if upd_date:
        stale = upd_date != str(date.today())
    else:
        # 沒有 date 的舊格式：改用檔案 mtime 判斷（updated 是必寫欄位，用 `not updated` 會恆為 False）
        try:
            stale = date.fromtimestamp(os.path.getmtime(p)) != date.today()
        except OSError:
            stale = not updated
    # 盤中凍結：tick 斷線後 updated 仍會是現在時間，要看最後一筆 tick 才知道階段停了多久
    last_tick = d.get('last_tick')
    if not stale and last_tick:
        try:
            lt = datetime.combine(date.today(), datetime.strptime(last_tick, '%H:%M:%S').time())
            now = datetime.now()
            # 只在盤中判斷：收盤後 tick 本來就會停，不能當成斷線
            in_session = now.hour < 13 or (now.hour == 13 and now.minute <= 30)
            if in_session and (now - lt).total_seconds() > 360:
                stale = True
        except ValueError:
            pass
    # 卡片以 updated 當重繪鍵；跨日 stale 翻轉時字串若沒變，畫面會一直停在舊狀態。
    # 帶上日期、stale 時加註記，確保重繪鍵一定會變。
    shown = f'{upd_date} {updated}' if (upd_date and updated) else updated
    if stale and shown:
        shown += '（非盤中）'
    return {'rows': rows, 'updated': shown, 'stale': stale}, _mtime(p)


def _stop_loss_amount(baseline: float, shares: float, stop_pct: float) -> float:
    """停損出場時實際會虧掉的金額（價格損失 + 手續費 + 交易稅），即 R 倍數的 1R。"""
    stop_price = baseline * (1 - stop_pct)
    price_loss = (baseline - stop_price) * shares
    cost = (baseline * FEE_RATE + stop_price * FEE_RATE + stop_price * TAX_RATE) * shares
    return price_loss + cost


def _accumulate_month(months: dict, dt: str, results: list, hits: int,
                      day_net_pnl: float, day_cost: float, day_pct: float | None) -> None:
    """把一天的已比對結果累加到所屬月份的彙總（供每月結算表用）。"""
    m = months.setdefault(dt[:7], {
        'month': dt[:7], 'checked_days': 0, 'picks': 0, 'hits': 0,
        'net_pnl': 0.0, 'cost': 0.0, 'r_sum': 0.0, 'r_count': 0,
        'win_days': 0, 'lose_days': 0, 'flat_days': 0, 'streak': 0,
        'max_win_streak': 0, 'max_loss_streak': 0,
        'best_day': None, 'worst_day': None,
    })
    m['checked_days'] += 1
    m['picks'] += len(results)
    m['hits'] += hits
    m['net_pnl'] += day_net_pnl
    m['cost'] += day_cost
    day_r = [r['r_multiple'] for r in results if r.get('r_multiple') is not None]
    m['r_sum'] += sum(day_r)
    m['r_count'] += len(day_r)

    # 連勝／連敗：走訪方向不影響「最長連續」的長度，故與 days 同為新到舊也沒問題
    if day_net_pnl > 0:
        m['win_days'] += 1
        m['streak'] = m['streak'] + 1 if m['streak'] > 0 else 1
    elif day_net_pnl < 0:
        m['lose_days'] += 1
        m['streak'] = m['streak'] - 1 if m['streak'] < 0 else -1
    else:
        m['flat_days'] += 1
        m['streak'] = 0
    m['max_win_streak'] = max(m['max_win_streak'], m['streak'])
    m['max_loss_streak'] = max(m['max_loss_streak'], -m['streak'])

    # 當沖的 track_results 沒有 buy_shares（固定 1 張），day_cost 會是 0，
    # 但最佳／最差單日仍有意義，所以用「有沒有可計價的結果」來判斷。
    if results and any(r.get('net_pnl') is not None for r in results):
        day = {'date': dt, 'net_pnl': day_net_pnl, 'net_pnl_pct': day_pct, 'picks': len(results)}
        if m['best_day'] is None or day_net_pnl > m['best_day']['net_pnl']:
            m['best_day'] = day
        if m['worst_day'] is None or day_net_pnl < m['worst_day']['net_pnl']:
            m['worst_day'] = day


def _finalize_months(months: dict) -> list:
    """月份彙總收尾：補上比率欄位，依時間正序回傳（舊→新，方便看趨勢）。"""
    out = []
    for key in sorted(months):
        m = months[key]
        m['hit_rate'] = round(m['hits'] / m['picks'] * 100, 1) if m['picks'] else None
        m['net_pnl_pct'] = round(m['net_pnl'] / m['cost'] * 100, 2) if m['cost'] else None
        m['avg_r'] = round(m['r_sum'] / m['r_count'], 2) if m['r_count'] else None
        del m['r_sum']
        out.append(m)
    return out


def _track_history(track_path: str, r_stop_pct: float | None = None):
    """通用歷史紀錄整理：依日期新到舊排序 + 累積命中率 + 累積損益（供 swing/daytrade history 共用）。

    r_stop_pct 提供時，為每筆結果附上 R 倍數（淨損益 ÷ 停損出場實際虧損）。
    """
    if not os.path.exists(track_path):
        return {'days': [], 'months': [], 'total_hits': 0, 'total_picks': 0, 'hit_rate': None,
                'total_net_pnl': 0, 'avg_r': None, 'r_count': 0, 'max_loss_streak': 0}
    with open(track_path, encoding='utf-8') as f:
        track = json.load(f)

    days = []
    months: dict[str, dict] = {}
    total_hits = total_picks = 0
    total_net_pnl = 0
    total_r = r_count = 0
    for dt in sorted(track, reverse=True):
        entry = track[dt]
        results = entry.get('track_results', [])
        if r_stop_pct:
            for r in results:
                risk = _stop_loss_amount(r['baseline'], r['buy_shares'], r_stop_pct) if r.get('net_pnl') is not None and r.get('buy_shares') else None
                r['r_multiple'] = round(r['net_pnl'] / risk, 2) if risk else None
        for r in results:
            if 'win' not in r and 'up' in r:
                r['win'] = (not r['up']) if r.get('side') == 'short' else r['up']
        hits = sum(1 for r in results if r.get('win', r.get('up')))
        day_net_pnl = sum(r['net_pnl'] for r in results if r.get('net_pnl') is not None)
        day_cost = sum(r['baseline'] * r['buy_shares'] for r in results if r.get('net_pnl') is not None and 'buy_shares' in r)
        day_pct = round(day_net_pnl / day_cost * 100, 2) if day_cost else None
        days.append({
            'date': dt, 'checked': entry.get('checked', False),
            'candidates': entry.get('candidates', []), 'results': results,
            'hits': hits, 'picks': len(results), 'net_pnl': day_net_pnl, 'net_pnl_pct': day_pct,
        })
        if entry.get('checked'):
            total_hits += hits
            total_picks += len(results)
            total_net_pnl += day_net_pnl
            total_r += sum(r['r_multiple'] for r in results if r.get('r_multiple') is not None)
            r_count += sum(1 for r in results if r.get('r_multiple') is not None)
            _accumulate_month(months, dt, results, hits, day_net_pnl, day_cost, day_pct)
    hit_rate = round(total_hits / total_picks * 100, 1) if total_picks else None
    avg_r = round(total_r / r_count, 2) if r_count else None
    # 最高連敗天數：當日淨損益為負算一敗；空手日與未比對日都不是虧損，中斷連敗
    max_streak = streak = 0
    for day in reversed(days):  # days 為新到舊，反轉成時間正序
        if day['checked'] and day['net_pnl'] < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
    return {'days': days, 'months': _finalize_months(months), 'total_hits': total_hits,
            'total_picks': total_picks, 'hit_rate': hit_rate, 'total_net_pnl': total_net_pnl,
            'avg_r': avg_r, 'r_count': r_count, 'max_loss_streak': max_streak}


def swing_history():
    """隔日沖候選歷史命中紀錄，供 /swing-history 頁面複查用。回傳依日期新到舊排序的清單 + 整體命中率 + 累積損益 + 每筆 R 倍數。"""
    d = _track_history(f'{CC}/telebot/data/swing_track.json', r_stop_pct=SWING_STOP_PCT)
    d['stop_pct'] = SWING_STOP_PCT * 100
    return d


def daytrade_history():
    """當沖候選歷史命中紀錄，供 /daytrade-history 頁面複查用。回傳依日期新到舊排序的清單 + 整體命中率 + 累積損益。"""
    return _track_history(f'{CC}/telebot/data/daytrade_track.json')


@_wrap
def intraday():
    """解析 intraday_monitor.log 今日訊號（格式：檢查 CODE NAME ... → 多方/空方推播已送出（信心 N%））"""
    p = f'{CC}/logs/intraday_monitor.log'
    with open(p, errors='replace') as f:
        lines = f.readlines()[-20000:]
    # 每次啟動時 FinMind/shioaji 都會印出帶完整日期的 log（如 "2026-08-07 09:00:03..."），
    # 用今天「第一次」啟動行當分界：取最後一次的話，程式盤中崩掉被 KeepAlive 重啟後，
    # 重啟前已推播的訊號會從卡片消失。
    # 優先認監控自己的啟動行：shioaji SDK 的 warning 也以日期開頭，若盤中才出現會把切點往後推，
    # 讓當天稍早的訊號憑空消失。找不到才退回舊行為（任何以今日日期開頭的行）。
    today_str = str(date.today())
    start_idx = -1
    for i, line in enumerate(lines):
        if line.startswith(today_str) and 'intraday_monitor' in line:
            start_idx = i
            break
    if start_idx < 0:
        start_idx = 0
        for i, line in enumerate(lines):
            if line.startswith(today_str):
                start_idx = i
    lines = lines[start_idx:]

    signals = []
    last_check = ''
    pending = None
    for line in lines:
        m = re.match(r'\[(\d{2}:\d{2}:\d{2})\] intraday_monitor 開始執行', line)
        if m:
            last_check = m.group(1)
            continue
        m = re.match(r'\s*檢查 (\w+) (\S+)', line)
        if m:
            pending = {'code': m.group(1), 'name': m.group(2)}
            continue
        m = re.search(r'→ (多方|空方)推播已送出（信心 (\d+)%）', line)
        if m and pending:
            signals.append({**pending, 'side': m.group(1), 'confidence': int(m.group(2)),
                            'at': last_check})
            pending = None
    # 監控程式沒在跑時卡片會一直顯示舊 log，看不出是當天還是上個月的：明示過期
    try:
        stale = date.fromtimestamp(os.path.getmtime(p)) != date.today()
    except OSError:
        stale = True
    return {'signals': signals[-20:], 'last_check': last_check, 'stale': stale}, _mtime(p)


_ma_names_cache = None

def invalidate_ma_names_cache():
    """清掉代號→名稱快取（設定檔改動後由呼叫方觸發）。"""
    global _ma_names_cache
    _ma_names_cache = None


def _ma_names():
    """從共用設定檔 config/ma_watchlist.json 取 代碼→中文名。"""
    global _ma_names_cache
    if _ma_names_cache is None:
        names = {}
        try:
            with open(f'{CC}/config/ma_watchlist.json', encoding='utf-8') as f:
                for s in json.load(f).get('stocks', []):
                    names[s['code']] = s['name']
        except Exception:
            pass
        _ma_names_cache = names   # 組完才指派，避免例外留下半滿快取
    return _ma_names_cache


@_wrap
def ma():
    p = f'{CC}/scripts/ma_monitor_state.json'
    state = _read_json(p)
    names = _ma_names()
    items = [{'key': k, 'name': names.get(k.split('_')[0], ''), **v} for k, v in state.items()]
    return items, _mtime(p)


@_wrap
def chips():
    d = _proxy('http://localhost:5850/api/data', ttl=300)
    return d, datetime.now().strftime('%Y-%m-%d %H:%M')


def _roc_to_iso(d: str) -> str:
    """民國年字串（如 1150811）轉西元 ISO 日期（2026-08-11）"""
    d = str(d)
    return f"{int(d[:-4]) + 1911}-{d[-4:-2]}-{d[-2:]}"


_STOCK_CODE_RE = re.compile(r'^\d{4}[A-Z]?$')  # 一般股票代碼（含特別股），排除權證/可轉債等衍生代碼


def _disposition_period(period: str, sep: str) -> tuple:
    parts = [p.strip().replace('/', '') for p in period.split(sep)]
    return _roc_to_iso(parts[0]), _roc_to_iso(parts[-1])


def _twse_punish_rows(url: str) -> list:
    # TWSE RWD 端點偶發回應超過 _proxy 預設 10s；放寬 timeout 避免誤報 cc_signal:disposition
    d = _proxy(url, timeout=45, ttl=1800)
    return (d or {}).get('data', [])


def _next_trading_day(iso_date: str) -> str:
    """處置期間最後一天的隔一個交易日（僅排除週末，未含國定假日）——
    處置「迄日」當天仍在處置中，實際解除限制（出關）是這一天之後的下一個交易日。"""
    d = date.fromisoformat(iso_date) + timedelta(days=1)
    while d.weekday() >= 5:  # 5=六 6=日
        d += timedelta(days=1)
    return d.isoformat()


def _tw_trading_holidays() -> set:
    """data/tw_market_holidays.json → ISO 休市日集合。"""
    try:
        with open(f'{CC}/data/tw_market_holidays.json', encoding='utf-8') as f:
            raw = json.load(f)
        return {d for year in raw.values() for d in year.get('days', [])}
    except (OSError, ValueError):
        return set()


def _latest_trading_day(iso: str, holidays: set) -> str:
    d = date.fromisoformat(iso)
    while d.weekday() >= 5 or d.isoformat() in holidays:
        d -= timedelta(days=1)
    return d.isoformat()


def _add_intraday_estimates(danger: list, today_iso: str) -> None:
    """連續 2 日第一款的個股：用現價估今日 6 日累積漲跌幅是否 ≥25%（只在盤中呼叫）。"""
    codes = [x['code'] for x in danger]
    if not codes:
        return
    snap = _proxy('http://localhost:5455/snapshot?codes=' + ','.join(codes), timeout=20, ttl=30)
    data = (snap or {}).get('data') or {}
    for x in danger:
        s = data.get(x['code']) or {}
        live = s.get('close')
        if not live:
            continue
        try:
            bars = _proxy(f'http://localhost:5455/daily_ohlcv?code={x["code"]}&days=12&priority=low',
                          timeout=40, ttl=900).get('bars') or []
        except Exception:
            continue
        closes = [float(b['close']) for b in bars
                  if b.get('date', '') < today_iso and b.get('close')]
        if len(closes) < 6:
            continue
        est = disp_predict.six_day_estimate(closes[-6:], float(live))
        x['est_pct'] = est
        x['est_hit'] = abs(est) >= disp_predict.SIX_DAY_THRESHOLD
        x['live_price'] = float(live)
        x['live_change_pct'] = s.get('change_rate')


def _disposition_forecast(current_items: dict, today_iso: str) -> dict:
    """處置股預測（規則見 disposition_predict.py）：今晚將被處置＋連續 2 日高危。

    注意股清單收盤後才公布，盤中查當日是空的：asof 還是前一交易日，
    danger 名單照算，並在盤中用現價估 est_pct 看今日會不會達門檻。
    """
    holidays = _tw_trading_holidays()
    start_iso = (date.fromisoformat(today_iso) - timedelta(days=60)).isoformat()
    url = ('https://www.twse.com.tw/rwd/zh/announcement/notice?response=json'
           f'&startDate={start_iso.replace("-", "")}&endDate={today_iso.replace("-", "")}')
    rows = (_proxy(url, timeout=45, ttl=600) or {}).get('data') or []
    items = disp_predict.parse_notice_rows(rows, start_iso=start_iso, end_iso=today_iso)
    asof = max((x['date'] for x in items), default=None)
    if not asof:
        return {'asof': None, 'today_notice': False, 'tonight': [], 'danger': []}
    disposed = {it['code'] for it in current_items.values()
                if it.get('start') and it.get('end') and it['start'] <= asof <= it['end']}
    out = disp_predict.predict(items, disposed, holidays)
    # 卡片只列一般股票（4 碼，可含特別股字母），權證/可轉債雜訊太多
    out['tonight'] = [x for x in out['tonight'] if _STOCK_CODE_RE.match(x['code'])]
    out['danger'] = [x for x in out['danger'] if _STOCK_CODE_RE.match(x['code'])]
    latest_td = _latest_trading_day(today_iso, holidays)
    out['today_notice'] = asof >= latest_td        # 已含最近交易日的注意股清單
    mins = datetime.now().hour * 60 + datetime.now().minute
    if (today_iso == latest_td and not out['today_notice'] and out['danger']
            and 9 * 60 <= mins <= 13 * 60 + 35):
        _add_intraday_estimates(out['danger'], today_iso)
    return out


@_wrap
def disposition():
    """未來7天內仍處置中股票 + 明日真出關股（TWSE + TPEx 官方資料，30分鐘快取）

    同一檔股票違規次數多的話會有多筆處置公告（第一次/第二次/第三次處置…），
    取「結束日期最晚」的那筆代表目前實際狀態——避免把「出關又緊接著入關」的股票誤判為已出關。
    只看一般股票代碼（4碼數字，可含特別股字母），排除權證/可轉債等衍生證券。

    TWSE 資料源用 www.twse.com.tw 的 RWD 端點而非 openapi.twse.com.tw：後者只列「目前已生效」的處置，
    當天剛公布、尚未開始生效的新一輪處置（例如處置起始日是明天）不會出現，會漏抓「出關又入關」的情況。
    RWD 端點不帶日期參數時才會包含當天最新公布（帶日期區間查歷史反而還沒建檔進去），
    所以這裡「不帶參數」+「查過去30天」兩次都抓，合併起來才完整。
    """
    # 45天：處置期間通常在1個月內結束，抓寬一點避免漏掉公布較早、但期間仍在延續的處置
    history_start = (date.today() - timedelta(days=45)).strftime('%Y%m%d')
    today_str = date.today().strftime('%Y%m%d')
    twse_latest = _twse_punish_rows('https://www.twse.com.tw/rwd/zh/announcement/punish?response=json')
    twse_history = _twse_punish_rows(
        f'https://www.twse.com.tw/rwd/zh/announcement/punish?startDate={history_start}&endDate={today_str}&response=json'
    )

    tpex = _proxy('https://www.tpex.org.tw/openapi/v1/tpex_disposal_information', timeout=45, ttl=1800)

    items = []
    for row in twse_latest + twse_history:
        try:
            code = str(row[2])
            if not _STOCK_CODE_RE.match(code):
                continue
            start, end = _disposition_period(row[6], '～')
            items.append({'code': code, 'name': row[3], 'market': 'TWSE',
                           'start': start, 'end': end, 'reason': row[5]})
        except (ValueError, IndexError, TypeError):
            continue
    for r in (tpex or []):
        code = r.get('SecuritiesCompanyCode', '')
        if not _STOCK_CODE_RE.match(code):
            continue
        try:
            start, end = _disposition_period(r.get('DispositionPeriod', ''), '~')
            items.append({'code': code, 'name': r.get('CompanyName'), 'market': 'TPEx',
                           'start': start, 'end': end, 'reason': r.get('DispositionReasons', '')})
        except (ValueError, IndexError):
            continue

    # 同一代碼取結束日期最晚的那筆，代表目前真實處置狀態
    current = {}
    for it in items:
        prev = current.get(it['code'])
        if prev is None or it['end'] > prev['end']:
            current[it['code']] = it
    for it in current.values():
        it['exit_date'] = _next_trading_day(it['end'])  # 出關日＝迄日的下一個交易日，非迄日本身

    today_iso = date.today().isoformat()
    window_end = (date.today() + timedelta(days=7)).isoformat()
    tomorrow_iso = (date.today() + timedelta(days=1)).isoformat()

    tomorrow_exit = [v for v in current.values() if v['exit_date'] == tomorrow_iso]
    # 明日已出關的不重複列在「未來7天仍處置中」，兩份清單互斥
    still_in = sorted(
        [v for v in current.values()
         if v['end'] >= today_iso and v['start'] <= window_end and v['exit_date'] != tomorrow_iso],
        key=lambda v: v['exit_date']
    )

    try:
        predict = _disposition_forecast(current, date.today().isoformat())
    except Exception:
        predict = {'asof': None, 'today_notice': False, 'tonight': [], 'danger': []}
    return ({'recent': still_in, 'tomorrow_exit': tomorrow_exit, 'predict': predict},
            datetime.now().strftime('%Y-%m-%d %H:%M'))


@_wrap
def news():
    stats = _proxy('http://localhost:5300/api/stats', ttl=300)
    return stats, stats.get('last_updated', '')


@_wrap
def market_fear():
    md = f'{CC}/market-dashboard'
    out = {}
    try:
        fg = _read_json(f'{md}/fg_history.json')
        if fg:
            last_day = sorted(fg)[-1]
            out['fear_greed'] = {'date': last_day, **fg[last_day]}
    except Exception:
        out['fear_greed'] = None
    try:
        out['sp_vs_ma'] = _read_json(f'{md}/sp_state.json')
    except Exception:
        out['sp_vs_ma'] = None
    for key, path, kind in [
        ('bofa_bb', f'{md}/bb_cache.json', 'history'),
        ('buffett_cash', f'{md}/buffett_cache.json', 'history'),
        ('hindenburg', f'{md}/hindenburg_cache.json', 'history'),
        ('cape', f'{md}/cape_cache.json', 'xy'),
        ('m1b', f'{md}/m1b_cache.json', 'xy'),
        ('margin_ratio', f'{md}/margin_cache.json', 'xy'),
    ]:
        try:
            d = _read_json(path)
            hist = d['history'] if kind == 'history' else d
            out[key] = hist[-1] if hist else None
        except Exception:
            out[key] = None
    try:
        out['alert_grid'] = _read_json(f'{md}/alert_grid.json')
    except Exception:
        out['alert_grid'] = None
    return out, _mtime(f'{md}/index.html')


# ── 投組 / 健康 / 生活 ───────────────────────────

@_wrap
def portfolio():
    d = _proxy('http://localhost:5800/api/data', timeout=20, ttl=300)
    return d, datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def health_all():
    out = {'services': None, 'log_scan': None}
    try:
        out['services'] = _proxy('http://localhost:5600/api/status', timeout=45, ttl=120)
    except Exception as e:
        out['services'] = {'error': str(e)}
    p = f'{CC}/logs/log_scan_report.json'
    try:
        out['log_scan'] = _read_json(p)
    except Exception:
        pass
    return out, _mtime(p)


@_wrap
def skilltree():
    p = f'{CC}/skill-tree/skill_tree.db'
    con = _ro_db(p)
    cats = con.execute(
        'SELECT c.name, c.emoji, COUNT(s.id) FROM categories c '
        'LEFT JOIN skills s ON s.category_id = c.id GROUP BY c.id'
    ).fetchall()
    total_xp = con.execute('SELECT COALESCE(SUM(xp), 0) FROM xp_logs').fetchone()[0]
    con.close()
    return {'categories': [{'name': n, 'emoji': e, 'skills': c} for n, e, c in cats],
            'total_xp': total_xp}, _mtime(p)


@_wrap
def stock_query(symbol: str):
    d = _proxy(f'http://localhost:5100/api/analyze?symbol={symbol}', timeout=25, ttl=60)
    return d, datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def sim_invest():
    accounts = _proxy('http://localhost:5250/api/accounts', ttl=300)
    out = []
    for a in accounts:
        detail = _proxy(f"http://localhost:5250/api/account/{a['id']}", ttl=300)
        latest = detail.get('latest') or {}
        out.append({
            'id': a['id'], 'name': a['name'],
            'total_value_twd': latest.get('total_value_twd'),
            'unrealized_pnl_twd': latest.get('unrealized_pnl_twd'),
        })
    return out, datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def daily_stock_analysis():
    d = _proxy('http://localhost:5650/api/v1/history?limit=5', ttl=300)
    return d.get('items', []), datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def market_cycle():
    # /api/chart-data 每日首次查詢會向 FinMind 抓取 TAIEX 資料（taiex_data timeout=20s），
    # 偶發超過 _proxy 預設 10s；放寬 timeout 避免誤報 cc_signal:market_cycle
    d = _proxy('http://localhost:5905/api/chart-data', timeout=35, ttl=300)
    stages = (d.get('position') or {}).get('stages') or {}
    return {'econ': stages.get('econ', []), 'market': stages.get('market', [])}, \
        datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def foreign_return():
    """外資回頭三訊號（scripts/foreign_return_monitor.py 盤後產生的狀態檔）。"""
    try:
        d = _read_json(f'{CC}/data/foreign_return_status.json')
    except Exception:
        return None, ''
    return d, d.get('updated_at', '')


@_wrap
def market_analysis():
    # /api/live 首次查詢會依序打 shioaji gateway(15s)、新浪(8s×2)、yfinance、TWSE 等外部源，
    # 偶發慢一點就超過 _proxy 預設 10s；放寬 timeout 避免誤報 cc_signal:market_analysis
    analysis = _proxy('http://localhost:5350/api/analysis', timeout=15, ttl=300)
    live = _proxy('http://localhost:5350/api/live', timeout=45, ttl=60)

    hit_rates = analysis.get('hit_rates') or {}
    same_dir = hit_rates.get('sox_tsm_same_dir_twii_same') or {}
    next_day_up = same_dir.get('up', 0)  # 費半+台積電ADR 同漲→隔日台股同漲 %

    intraday_types = analysis.get('intraday_types') or []
    top_type = intraday_types[0] if intraday_types else None

    index_change_pct = (live.get('index') or {}).get('change_pct', 0)

    return {
        'top_type': top_type,
        'hit_up': next_day_up,
        'index_change_pct': index_change_pct,
    }, datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def guru_tracker():
    data = _proxy('http://localhost:5910/api/holders', ttl=300)
    holders = data.get('holders') or []
    steven = (data.get('steven_zhou') or [{}])[0]
    top3 = steven.get('top3') or []
    return {
        'holder_count': len(holders),
        'steven_zhou_count': steven.get('holding_count'),
        'steven_zhou_top': top3[0]['ticker'] if top3 else None,
    }, datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def learn_system():
    d = _proxy('http://localhost:5990/api/domains', ttl=120)
    return d.get('domains', []), datetime.now().strftime('%Y-%m-%d %H:%M')


@_wrap
def orchestrator():
    """agent-orchestrator 任務佇列（唯讀 queue.db，不碰 orchestrator 任何檔案）。"""
    p = f'{CC}/agent-orchestrator/queue.db'
    con = _ro_db(p)
    counts = {r[0]: r[1] for r in
              con.execute('SELECT status, COUNT(*) FROM tasks GROUP BY status')}
    rows = con.execute(
        "SELECT title, status, created_at, started_at, finished_at FROM tasks"
        " ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'blocked' THEN 1"
        " WHEN 'pending' THEN 2 ELSE 3 END, created_at DESC LIMIT 8"
    ).fetchall()
    con.close()
    now = time.time()
    recent = []
    for title, status, created, started, finished in rows:
        ts = started if status == 'running' else (
            finished if status in ('done', 'failed') else created)
        recent.append({'title': title, 'status': status,
                       'ago': _ago(now - (ts or created))})
    return {'counts': {s: counts.get(s, 0) for s in
                       ('pending', 'running', 'blocked', 'done', 'failed')},
            'recent': recent}, _mtime(p)


FUTURES_DIR = f'{CC}/data/futures_daily'
FUTURES_TARGET_DAYS = 30   # 累積天數門檻（未達前只顯示進度，不做結論）


@_wrap
def futures_shadow():
    """期貨基差影子驗證：每日累積的個股期貨收盤 vs 隔日沖候選的隔日報酬。
    期交所 OpenAPI 只給最近交易日，必須逐日累積才有樣本。"""
    import glob
    files = sorted(glob.glob(f'{FUTURES_DIR}/*.json'))
    track = _read_json(f'{CC}/telebot/data/swing_track.json') or {}
    samples = []
    for fp in files:
        with open(fp, encoding='utf-8') as f:
            d = json.load(f)
        date = d.get('date')
        by_stock = {c['stock']: c for c in d.get('contracts', {}).values()}
        for r in (track.get(date) or {}).get('track_results', []):
            c = by_stock.get(r.get('code'))
            base = r.get('baseline')
            if not c or not base or r.get('pct') is None:
                continue
            basis = (c['last'] - base) / base * 100
            samples.append({'date': date, 'code': r['code'], 'name': r.get('name', ''),
                            'basis': round(basis, 2), 'pct': r['pct']})
    groups = []
    for lo, hi, label in [(-99, -0.5, '逆價差 <-0.5%'), (-0.5, 0.5, '平價差'),
                          (0.5, 99, '正價差 >0.5%')]:
        v = [s['pct'] for s in samples if lo <= s['basis'] < hi]
        groups.append({'label': label, 'n': len(v),
                       'avg': round(sum(v) / len(v), 2) if v else None,
                       'win': round(sum(1 for x in v if x > 0) / len(v) * 100, 1) if v else None})
    updated = datetime.fromtimestamp(os.path.getmtime(files[-1])).strftime('%Y-%m-%d %H:%M') if files else ''
    return {
        'days': len(files), 'target_days': FUTURES_TARGET_DAYS,
        'samples': len(samples), 'groups': groups,
        'ready': len(files) >= FUTURES_TARGET_DAYS and len(samples) >= 30,
        'latest': samples[-5:],
    }, updated


@_wrap
def holiday_guard():
    """連假守衛：質押維持率、壓力測試、下次連假（proxy 5991 儀表板）。"""
    # /api/status 快取過期時會同步抓 gateway、行事曆、地緣新聞與 Jev（外部 timeout 合計可超過 30s），
    # 30s 會誤報 cc_signal:holiday_guard；放寬 timeout 避免上游偶發慢就失敗
    d = _proxy('http://127.0.0.1:5991/api/status', timeout=240, ttl=30)
    return d, d.get('ts', '')



# ── 日內空方控盤檢查（弱勢盤時間軸） ───────────────────────────
_weakday_cache: dict = {}


def _twse_5s(date_str: str):
    """抓證交所「每 5 秒」指數與委託成交統計（成交值加權均價線用）。"""
    key = ('weakday', date_str, int(time.time() // 30))
    hit = _weakday_cache.get('data')
    if hit and hit[0] == key[2] and hit[1] == date_str:
        return hit[2]
    base = 'https://www.twse.com.tw/exchangeReport/'
    out = []
    for name in ('MI_5MINS_INDEX', 'MI_5MINS'):
        url = f'{base}{name}?response=json&date={date_str}'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read())
        if data.get('stat') != 'OK':
            raise ValueError(f'{name} 無資料')
        out.append(data['data'])
    _weakday_cache['data'] = (key[2], date_str, out)
    return out


def _w_num(v):
    try:
        return float(str(v).replace(',', ''))
    except (TypeError, ValueError):
        return None



_LEADERS = (('2330', '台積電'), ('2454', '聯發科'), ('2317', '鴻海'))


def _leader_quotes():
    """三大權值股即時價：z=現價, o=開盤, l=日低。快取 30 秒。"""
    key = ('leaders', int(time.time() // 30))
    hit = _cache.get('leaders')
    if hit and hit[0] == key[1]:
        return hit[1]
    ch = '|'.join(f'tse_{c}.tw' for c, _n in _LEADERS)
    url = f'https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={ch}&json=1&delay=0'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read())
    out = []
    for row in data.get('msgArray', []):
        name = dict(_LEADERS).get(row.get('c'), row.get('n') or row.get('c'))
        out.append({
            'code': row.get('c'),
            'name': name,
            'price': _w_num(row.get('z')),
            'open': _w_num(row.get('o')),
            'low': _w_num(row.get('l')),
            'high': _w_num(row.get('h')),
        })
    _cache['leaders'] = (key[1], out)
    return out


def _gateway_market_open(now=None):
    """只在台股盤中允許查詢型 gateway 分鐘 K；週末與休市日也不打。"""
    current = now or datetime.now().astimezone()
    if current.weekday() >= 5:
        return False
    try:
        with open(f'{CC}/data/tw_market_holidays.json', encoding='utf-8') as f:
            raw = json.load(f)
        holidays = {d for year in raw.values() for d in year.get('days', [])}
    except (OSError, ValueError):
        holidays = set()
    if current.date().isoformat() in holidays:
        return False
    minutes = current.hour * 60 + current.minute
    return 8 * 60 + 55 <= minutes <= 13 * 60 + 35


def _gateway_structure(today):
    """用 shioaji-gateway（IX0001 加權指數 1 分 K）組出與 _market_structure 相同的結構。

    2026-12-10：證交所 5 分鐘資料盤中常常還沒就緒（is_today=False），
    日內控盤檢查因此整天被跳過、從未推播。盤中改用 shioaji 即時 1 分 K。
    """
    if not _gateway_market_open():
        return None
    try:
        d = _proxy('http://localhost:5455/intraday?code=IX0001', timeout=20, ttl=30)
    except Exception:
        return None
    pts = (d or {}).get('points') or []
    if len(pts) < 3:
        return None

    bars_d = []
    try:
        bars_d = (_proxy('http://localhost:5455/daily_ohlcv?code=IX0001&days=5',
                         timeout=20, ttl=300).get('bars') or [])
    except Exception:
        pass
    today_str = today.strftime('%Y-%m-%d')
    open_px = next((b.get('open') for b in bars_d if b.get('date') == today_str), None)
    prev_close = next((b.get('close') for b in reversed(bars_d)
                       if b.get('date') != today_str and b.get('close')), None)

    vols = [(p['t'] + ':00', float(p.get('volume') or 0), float(p['price']),
             float(p.get('high') or p['price']), float(p.get('low') or p['price']))
            for p in pts if p.get('price')]
    if not vols:
        return None
    px = [(t, price) for t, _v, price, _h, _l in vols]
    open_px = open_px or px[0][1]
    prev_close = prev_close or px[0][1]

    vwap = {}
    s_pv = s_v = 0.0
    for t, v, price, _h, _l in vols:
        if v <= 0:
            continue
        s_pv += price * v
        s_v += v
        vwap[t] = s_pv / s_v

    def val_at(ts):
        got = None
        for t, p in px:
            if t <= ts:
                got = p
            else:
                break
        return got

    def vwap_at(ts):
        got = None
        for t, v in vwap.items():
            if t <= ts:
                got = v
            else:
                break
        return got

    last_t, last_px = px[-1]
    high = max(p for _t, p in px)
    low = min(p for _t, p in px)
    early = [p for t, p in px if t <= '10:30:00']
    early_low = min(early) if early else low
    early_high = max(early) if early else high
    after = [p for t, p in px if t > '10:30:00']
    rebound_high = max(after) if after else None
    pullback_low = min(after) if after else None

    # 量能方向：以相鄰分鐘的價格變化分配成交量（近似）
    down_v = up_v = 0.0
    prev_p = None
    for _t, v, price, _h, _l in vols:
        if prev_p is not None and v > 0:
            if price < prev_p:
                down_v += v
            elif price > prev_p:
                up_v += v
        prev_p = price
    vol_total = down_v + up_v

    # 開盤三根 5 分 K（由 1 分 K 聚合）
    bars = []
    for start, end in (('09:00:00', '09:05:00'), ('09:05:00', '09:10:00'), ('09:10:00', '09:15:00')):
        seg = [(t, price, h, l) for t, _v, price, h, l in vols if start < t <= end]
        if not seg:
            continue
        bars.append({'open': seg[0][1], 'close': seg[-1][1],
                     'low': min(x[3] for x in seg), 'high': max(x[2] for x in seg)})

    try:
        leaders = []
        for q in _leader_quotes():
            if q['price'] is None or q['open'] is None or q['low'] is None:
                continue
            at_low = q['price'] <= q['low'] * 1.003
            below_open = q['price'] < q['open']
            leaders.append({**q, 'state': 'bear' if (at_low and below_open) else 'neutral'})
    except Exception:
        leaders = []

    now = datetime.now().astimezone()
    p930, p1030, v1030 = val_at('09:30:00'), val_at('10:30:00'), vwap_at('10:30:00')
    return {
        'ok': True,
        'date': today_str,
        'is_today': True,
        'stale': False,
        'source': 'shioaji',
        'now_hm': now.strftime('%H:%M:%S'),
        'as_of': last_t,
        'prev_close': round(prev_close, 2),
        'open': round(open_px, 2),
        'price': round(last_px, 2),
        'change': round(last_px - prev_close, 2),
        'change_pct': round((last_px / prev_close - 1) * 100, 2) if prev_close else None,
        'vwap': round(vwap.get(last_t) or 0, 2) or None,
        'p930': round(p930, 2) if p930 else None,
        'p1030': round(p1030, 2) if p1030 else None,
        'v1030': round(v1030, 2) if v1030 else None,
        'p1230': round(val_at('12:30:00'), 2) if val_at('12:30:00') else None,
        'early_low': round(early_low, 2),
        'early_high': round(early_high, 2),
        'rebound_high': round(rebound_high, 2) if rebound_high else None,
        'pullback_low': round(pullback_low, 2) if pullback_low else None,
        'high': round(high, 2),
        'low': round(low, 2),
        'volume': {
            'down_pct': round(down_v / vol_total * 100) if vol_total else None,
            'up_pct': round(up_v / vol_total * 100) if vol_total else None,
        },
        'opening_bars': [{'open': round(b['open'], 1), 'close': round(b['close'], 1),
                          'low': round(b['low'], 1), 'high': round(b['high'], 1)} for b in bars],
        'opening_bear': (len(bars) == 3 and all(b['close'] < b['open'] for b in bars)
                         and bars[1]['low'] < bars[0]['low'] and bars[2]['low'] < bars[1]['low']),
        'opening_bull': (len(bars) == 3 and all(b['close'] > b['open'] for b in bars)
                         and bars[1]['high'] > bars[0]['high'] and bars[2]['high'] > bars[1]['high']),
        'leaders': leaders,
    }


def _market_structure():
    """盤中結構共用資料：指數路徑、均價線、早盤高低、反彈/回檔、量能、權值股。"""
    today = datetime.now().astimezone().date()
    idx_rows = vol_rows = None
    used = None
    for back in range(0, 8):
        d = today - timedelta(days=back)
        if d.weekday() >= 5:
            continue
        ds = d.strftime('%Y%m%d')
        try:
            idx_rows, vol_rows = _twse_5s(ds)
        except Exception:
            continue
        if idx_rows:
            used = d
            break
    if not idx_rows:
        gw = _gateway_structure(today)
        return gw if gw else {'ok': False, 'stale': True,
                              'reason': '抓不到證交所 5 秒指數資料', 'stages': []}

    # 盤中證交所資料常還是上一個交易日 → 改用 shioaji 即時 1 分 K
    if used != today:
        gw = _gateway_structure(today)
        if gw:
            return gw

    px = [(r[0], _w_num(r[1])) for r in idx_rows if _w_num(r[1]) is not None]
    amt = [(r[0], _w_num(r[7]) or 0.0, _w_num(r[6]) or 0.0) for r in vol_rows]
    qty = dict((t, q) for t, _a, q in amt)
    px_map = dict(px)
    traded = [t for t, q in qty.items() if q and q > 0]
    open_t = min(traded) if traded else px[0][0]
    open_px = px_map.get(open_t) or px[0][1]
    prev_close = px[0][1]

    # 成交值加權均價線（券商分時圖的黃線算法）
    vwap = {}
    prev_amt = 0.0
    s_pv = 0.0
    s_v = 0.0
    for t, a, _q in amt:
        d_amt = a - prev_amt
        prev_amt = max(prev_amt, a)
        p = px_map.get(t)
        if p is None or d_amt <= 0:
            continue
        s_pv += p * d_amt
        s_v += d_amt
        if s_v > 0:
            vwap[t] = s_pv / s_v

    def val_at(ts):
        got = None
        for t, p in px:
            if t <= ts:
                got = p
            else:
                break
        return got

    def vwap_at(ts):
        got = None
        for t, v in vwap.items():
            if t <= ts:
                got = v
            else:
                break
        return got

    last_t, last_px = px[-1]
    high = max(p for _t, p in px)
    low = min(p for _t, p in px)
    early = [p for t, p in px if t <= '10:30:00']
    early_low = min(early) if early else low
    after = [p for t, p in px if t > '10:30:00']
    rebound_high = max(after) if after else None

    # 量能：用 5 分鐘為單位，比該段開盤/收盤決定是漲段或跌段（5 秒雜訊太大）
    bins: dict = {}
    prev_a = 0.0
    for t, a, _q in amt:
        d_amt = a - prev_a
        prev_a = max(prev_a, a)
        p = px_map.get(t)
        if p is None:
            continue
        bucket = t[:4] + '0'          # 09:0x / 09:1x → 09:00 / 09:10（以 10 分為界）
        b = bins.setdefault(bucket, {'first': p, 'last': p, 'amt': 0.0})
        b['last'] = p
        if d_amt > 0:
            b['amt'] += d_amt
    down_amt = up_amt = 0.0
    for b in bins.values():
        if b['last'] < b['first']:
            down_amt += b['amt']
        elif b['last'] > b['first']:
            up_amt += b['amt']
    vol_total = down_amt + up_amt

    # 開盤八法：前三根 5 分 K 是否三連跌（收黑且低點逐根下降）
    bars = []
    for start, end in (('09:00:00', '09:05:00'), ('09:05:00', '09:10:00'), ('09:10:00', '09:15:00')):
        seg = [(t, p) for t, p in px if start < t <= end]
        if seg:
            bars.append({'open': seg[0][1], 'close': seg[-1][1],
                         'low': min(p for _t, p in seg), 'high': max(p for _t, p in seg)})
    if len(bars) == 3:
        all_black = all(b['close'] < b['open'] for b in bars)
        lower_lows = bars[1]['low'] < bars[0]['low'] and bars[2]['low'] < bars[1]['low']
        opening = {
            'state': 'bear' if (all_black and lower_lows) else 'neutral',
            'detail': ('三根 5 分 K 收黑且低點逐根下降' if (all_black and lower_lows)
                       else '未出現三連跌'),
            'bars': [{'open': round(b['open'], 1), 'close': round(b['close'], 1)} for b in bars],
        }
    else:
        opening = {'state': 'pending', 'detail': '尚未收滿 09:00–09:15 三根 5 分 K', 'bars': []}

    # 權值股同步破底：現價貼近日低且跌破開盤
    leaders = []
    try:
        for q in _leader_quotes():
            if q['price'] is None or q['open'] is None or q['low'] is None:
                continue
            at_low = q['price'] <= q['low'] * 1.003
            below_open = q['price'] < q['open']
            leaders.append({**q, 'state': 'bear' if (at_low and below_open) else 'neutral'})
    except Exception:
        leaders = []
    leader_bear = sum(1 for q in leaders if q['state'] == 'bear')

    now = datetime.now().astimezone()
    is_today = used == today
    stale = (not is_today) or now.strftime('%H:%M:%S') > '13:35:00' or now.strftime('%H:%M:%S') < '09:00:00'
    now_hm = now.strftime('%H:%M:%S')

    p930 = val_at('09:30:00')
    p1030 = val_at('10:30:00')
    v1030 = vwap_at('10:30:00')
    p1230 = val_at('12:30:00')
    early_high = max(early) if early else high
    pullback_low = min(after) if after else None

    return {
        'ok': True,
        'date': used.strftime('%Y-%m-%d'),
        'is_today': is_today,
        'stale': stale,
        'now_hm': now_hm,
        'as_of': last_t,
        'prev_close': round(prev_close, 2),
        'open': round(open_px, 2),
        'price': round(last_px, 2),
        'change': round(last_px - prev_close, 2),
        'change_pct': round((last_px / prev_close - 1) * 100, 2) if prev_close else None,
        'vwap': round(vwap.get(last_t) or 0, 2) or None,
        'p930': round(p930, 2) if p930 else None,
        'p1030': round(p1030, 2) if p1030 else None,
        'v1030': round(v1030, 2) if v1030 else None,
        'p1230': round(p1230, 2) if p1230 else None,
        'early_low': round(early_low, 2),
        'early_high': round(early_high, 2),
        'rebound_high': round(rebound_high, 2) if rebound_high else None,
        'pullback_low': round(pullback_low, 2) if pullback_low else None,
        'high': round(high, 2),
        'low': round(low, 2),
        'volume': {
            'down_pct': round(down_amt / vol_total * 100) if vol_total else None,
            'up_pct': round(up_amt / vol_total * 100) if vol_total else None,
        },
        'opening_bars': [{'open': round(b['open'], 1), 'close': round(b['close'], 1),
                          'low': round(b['low'], 1), 'high': round(b['high'], 1)} for b in bars],
        'opening_bear': (len(bars) == 3 and all(b['close'] < b['open'] for b in bars)
                         and bars[1]['low'] < bars[0]['low'] and bars[2]['low'] < bars[1]['low']),
        'opening_bull': (len(bars) == 3 and all(b['close'] > b['open'] for b in bars)
                         and bars[1]['high'] > bars[0]['high'] and bars[2]['high'] > bars[1]['high']),
        'leaders': leaders,
    }


TOL = 0.0008


def _weakday_data():
    m = _market_structure()
    if not m.get('ok'):
        return m
    tol, open_px = TOL, m['open']
    live_or_closed = m['now_hm'] >= '09:30:00' or not m['is_today']
    stages = []
    if m.get('p930') and live_or_closed:
        bear = m['p930'] < open_px * (1 - tol)
        _d = (m['p930'] / open_px - 1) * 100
        stages.append({'time': '09:30', 'label': '開盤價', 'state': 'bear' if bear else 'neutral',
                       'detail': f"09:30 {m['p930']:,.0f} {'跌破' if bear else '未跌破'} 開盤 {open_px:,.0f}"
                                 f"（{_d:+.2f}%，門檻 -{tol*100:.2f}%）"})
    else:
        stages.append({'time': '09:30', 'label': '開盤價', 'state': 'pending', 'detail': '尚未到 09:30'})

    if m.get('p1030') and m.get('v1030') and (m['now_hm'] >= '10:30:00' or not m['is_today']):
        bear2 = m['p1030'] < m['v1030'] * (1 - tol) and m['p1030'] <= m['early_low'] * (1 + tol)
        stages.append({'time': '10:30', 'label': '均價線 / 早盤低', 'state': 'bear' if bear2 else 'neutral',
                       'detail': f"10:30 {m['p1030']:,.0f}｜均價 {m['v1030']:,.0f}｜早盤低 {m['early_low']:,.0f}"})
    else:
        stages.append({'time': '10:30', 'label': '均價線 / 早盤低', 'state': 'pending', 'detail': '尚未到 10:30'})

    if m.get('rebound_high') and (m['now_hm'] >= '12:30:00' or not m['is_today']):
        no_break = m['price'] < m['rebound_high'] * (1 - tol)
        stages.append({'time': '12:30', 'label': '反彈高點', 'state': 'bear' if no_break else 'neutral',
                       'detail': f"現價 {m['price']:,.0f}｜反彈高 {m['rebound_high']:,.0f}｜{'未過' if no_break else '已過'}"})
    else:
        stages.append({'time': '12:30', 'label': '反彈高點', 'state': 'pending', 'detail': '尚未到 12:30'})

    score = sum(1 for s in stages if s['state'] == 'bear')
    if all(s['state'] == 'pending' for s in stages):
        verdict = '待開盤'
    elif score == 3:
        verdict = '空方控盤（一路走低）'
    elif score == 2:
        verdict = '偏空'
    elif score == 1:
        verdict = '中性偏空'
    else:
        verdict = '未見空方控盤'

    le = [{**q, 'state': 'bear' if (q['price'] <= q['low'] * 1.003 and q['price'] < q['open']) else 'neutral'}
          for q in m.get('leaders', [])]
    m.update({
        'stages': stages, 'score': score, 'verdict': verdict, 'leaders': le,
        'leader_bear': sum(1 for q in le if q['state'] == 'bear'),
        'opening': {'state': 'bear' if m['opening_bear'] else ('pending' if len(m['opening_bars']) < 3 else 'neutral'),
                    'detail': '三根 5 分 K 收黑且低點逐根下降' if m['opening_bear'] else '未出現三連跌',
                    'bars': m['opening_bars']},
    })
    return m


def _strongday_data():
    m = _market_structure()
    if not m.get('ok'):
        return m
    tol, open_px = TOL, m['open']
    stages = []
    if m.get('p930') and (m['now_hm'] >= '09:30:00' or not m['is_today']):
        bull = m['p930'] > open_px * (1 + tol)
        _d = (m['p930'] / open_px - 1) * 100
        stages.append({'time': '09:30', 'label': '開盤價', 'state': 'bull' if bull else 'neutral',
                       'detail': f"09:30 {m['p930']:,.0f} {'站上' if bull else '未站上'} 開盤 {open_px:,.0f}"
                                 f"（{_d:+.2f}%，門檻 +{tol*100:.2f}%）"})
    else:
        stages.append({'time': '09:30', 'label': '開盤價', 'state': 'pending', 'detail': '尚未到 09:30'})

    if m.get('p1030') and m.get('v1030') and (m['now_hm'] >= '10:30:00' or not m['is_today']):
        bull2 = m['p1030'] > m['v1030'] * (1 + tol) and m['p1030'] >= m['early_high'] * (1 - tol)
        stages.append({'time': '10:30', 'label': '均價線 / 早盤高', 'state': 'bull' if bull2 else 'neutral',
                       'detail': f"10:30 {m['p1030']:,.0f}｜均價 {m['v1030']:,.0f}｜早盤高 {m['early_high']:,.0f}"})
    else:
        stages.append({'time': '10:30', 'label': '均價線 / 早盤高', 'state': 'pending', 'detail': '尚未到 10:30'})

    if m.get('pullback_low') and (m['now_hm'] >= '12:30:00' or not m['is_today']):
        held = m['price'] > m['pullback_low'] * (1 + tol)
        stages.append({'time': '12:30', 'label': '回檔低點', 'state': 'bull' if held else 'neutral',
                       'detail': f"現價 {m['price']:,.0f}｜回檔低 {m['pullback_low']:,.0f}｜{'守住' if held else '跌破'}"})
    else:
        stages.append({'time': '12:30', 'label': '回檔低點', 'state': 'pending', 'detail': '尚未到 12:30'})

    score = sum(1 for s in stages if s['state'] == 'bull')
    if all(s['state'] == 'pending' for s in stages):
        verdict = '待開盤'
    elif score == 3:
        verdict = '多方控盤（一路走高）'
    elif score == 2:
        verdict = '偏多'
    elif score == 1:
        verdict = '中性偏多'
    else:
        verdict = '未見多方控盤'

    le = [{**q, 'state': 'bull' if (q['price'] >= q['high'] * 0.997 and q['price'] > q['open']) else 'neutral'}
          for q in m.get('leaders', [])]
    m.update({
        'stages': stages, 'score': score, 'verdict': verdict, 'leaders': le,
        'leader_bull': sum(1 for q in le if q['state'] == 'bull'),
        'opening': {'state': 'bull' if m['opening_bull'] else ('pending' if len(m['opening_bars']) < 3 else 'neutral'),
                    'detail': '三根 5 分 K 收紅且高點逐根上升' if m['opening_bull'] else '未出現三連漲',
                    'bars': m['opening_bars']},
    })
    return m


@_wrap
def weakday():
    d = _weakday_data()
    return d, f"{d.get('date','')} {d.get('as_of','')}".strip()


@_wrap
def strongday():
    d = _strongday_data()
    return d, f"{d.get('date','')} {d.get('as_of','')}".strip()


@_wrap
def fifty():
    """0050 回測卡：最新收盤／漲跌、全期年化、今年以來（backtest-0050/0050.db）。"""
    d = bt0050.snapshot()
    return d, d['date']


SIGNALS = {
    '0050': fifty, 'daytrade': daytrade, 'swing': swing, 'intraday': intraday, 'ma': ma,
    'chips': chips, 'news': news, 'market-fear': market_fear,
    'disposition': disposition, 'pullback': pullback, 'futures': futures_shadow,
    'vshape': vshape, 'holiday-guard': holiday_guard,
    'breakout20': breakout20, 'newhigh250': newhigh250, 'yin-after-high': yin_after_high,
    'paper': spec_paper, 'resonance': resonance, 'weakday': weakday, 'strongday': strongday,
}
