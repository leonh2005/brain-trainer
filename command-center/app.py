"""AI 指揮中心 — 統一入口儀表板（port 5950，對既有服務全唯讀）"""
import ipaddress
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
from datetime import datetime

import agent as agent_mod
import bonsai as bonsai_mod
import bt0050
import deepseek_pro as deepseek_pro_mod
import httpx
import jobs as jobs_mod
import route_planner
import sources
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

# 卡片連結透過 /svc/<port>/... 走反向代理，讓外網（Cloudflare Tunnel）也連得到
# 各服務的本機頁面，不必各自對外開洞。僅白名單內的 port 可被代理。
#
# 5990（learn-system）刻意不在名單內：它的 POST /api/questions/<id>/answer 會把
# 請求內容當程式碼執行，而這裡會轉發所有方法（含 POST）。本服務綁 0.0.0.0 且
# BasicAuthMiddleware 對私有來源 IP 跳過驗證（見該類別說明），一旦可被代理，
# 內網任何一台機器都能送程式碼進來執行——它是這份名單裡唯一會執行呼叫者程式碼
# 的服務，其餘都是唯讀資訊卡。該服務只在本機 http://127.0.0.1:5990/ 提供；
# command-center 的學習系統卡片仍以伺服器端的 sources._proxy 讀它的
# /api/domains，不受影響（見 sources.py 的 learn_system）。
PROXY_PORTS = {5070, 5100, 5250, 5300, 5350, 5380, 5400, 5460, 5500, 5501,
               5650, 5750, 5800, 5810, 5850, 5905, 5910, 5960, 5970, 5975,
               5980, 5981, 5982, 5991, 5995, 7799}
_PROXY_HOP_HEADERS = {
    'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
    'te', 'trailers', 'transfer-encoding', 'upgrade', 'content-encoding', 'content-length',
}

# 所有 /svc/ 代理的 HTML 卡片頁：統一在左上角放「回主控台」按鈕。
# 原本右下角的舊按鈕（href=localhost:5950）也直接在代理層搬到左上角並改成相對路徑 "/"，
# 這樣手機經 Tunnel 也點得到，且不必逐支服務改模板、重啟。
_HOME_BTN_STYLE = (
    "position:fixed;top:8px;left:8px;z-index:99999;background:#1f6feb;color:#fff;"
    "padding:5px 11px;border-radius:999px;text-decoration:none;"
    "font:600 12.5px -apple-system,'PingFang TC',sans-serif;box-shadow:0 3px 10px rgba(0,0,0,.3)"
)
_HOME_PAD_STYLE = '<style id="cc-home-pad">body{padding-top:44px !important}</style>'
_HOME_BTN_SNIPPET = _HOME_PAD_STYLE + f'<a id="cc-home-btn" href="/" style="{_HOME_BTN_STYLE}">🏠 回主控台</a>'
_HOME_LINK_RE = re.compile(r'href="https?://(?:localhost|127\.0\.0\.1):5950/?"')
_OLD_PILL_RE = re.compile(r'position\s*:\s*fixed\s*;\s*bottom\s*:\s*16px\s*;\s*right\s*:\s*16px')
_HOME_LINK_TEXT_RE = re.compile(r'回指揮中心|回主控台')


def _inject_home_nav(html: str) -> str:
    """在 /svc/ 代理的 HTML 頁面左上角統一「回主控台」按鈕（舊右下角按鈕搬到左上角）。"""
    html = _HOME_LINK_RE.sub('href="/"', html)
    html = _OLD_PILL_RE.sub('position:fixed;top:8px;left:8px', html)
    html = html.replace('← 回指揮中心', '🏠 回主控台')
    if 'cc-home-pad' in html:
        return html
    if _HOME_LINK_TEXT_RE.search(html):
        # 頁面本身已有回主控台／回指揮中心連結 → 只補上方 padding，避免被左上角按鈕蓋到
        if '</head>' in html:
            return html.replace('</head>', _HOME_PAD_STYLE + '</head>', 1)
        return _HOME_PAD_STYLE + html
    idx = html.rfind('</body>')
    if idx == -1:
        return html + _HOME_BTN_SNIPPET
    return html[:idx] + _HOME_BTN_SNIPPET + html[idx:]

app = FastAPI(title='command-center')
templates = Jinja2Templates(directory='templates')

# 陽台盆栽紀錄是專案外的靜態頁，頁面用相對路徑載 photos/，整包目錄掛起來卡片才能直接連。
# check_dir=False：資料夾不見時只讓這張卡 404，不要讓整個指揮中心起不來。
app.mount('/balcony-plants',
          StaticFiles(directory=f'{sources.CC}/balcony-plants', html=True, check_dir=False),
          name='balcony-plants')

# 卡片／區塊排序存後端檔案（原本在瀏覽器 localStorage，換裝置或清快取就還原）
_CARD_ORDER_FILE = f'{sources.CC}/command-center/card_order.json'

# 均線監控追蹤標的（與 scripts/ma_monitor.py 共用的設定檔；可用 /ma-watchlist 編輯）
_MA_WATCHLIST_FILE = f'{sources.CC}/config/ma_watchlist.json'

# 持倉新聞監控的標的清單（與 portfolio-news/portfolio_news.py 共用的設定檔）
_HOLDINGS_FILE = f'{sources.CC}/config/portfolio_holdings.json'
_HOLDINGS_PROBE = (f'{sources.CC}/portfolio-news/.venv/bin/python',
                   f'{sources.CC}/portfolio-news/portfolio_news.py')

# YouTube 追蹤頻道（與 ~/youtube-monitor/youtube_monitor.py 共用的設定檔）
_YT_DIR = os.path.expanduser('~/youtube-monitor')
_YT_CHANNELS_FILE = f'{_YT_DIR}/channels.json'
_YT_CHANNEL_IDS_FILE = f'{_YT_DIR}/channel_ids.json'

# 陽台盆栽紀錄的資料檔（/balcony-plants/ 靜態頁的唯一資料來源）
_PLANTS_DIR = f'{sources.CC}/balcony-plants'
_PLANTS_FILE = f'{_PLANTS_DIR}/plants.json'
_PLANTS_PHOTOS = f'{_PLANTS_DIR}/photos'
_PHOTO_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
_PHOTO_MAX_BYTES = 10 * 1024 * 1024
_GEMINI_KEY_FILE = f'{sources.CC}/.secrets/gemini_key.txt'
_GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
_GEMINI_MODELS = ('gemini-2.5-flash-lite', 'gemini-3.1-flash-lite', 'gemini-3-flash-preview')
_OPENCODE_GO_URL = 'https://opencode.ai/zen/go/v1/chat/completions'
_OPENCODE_GO_MODEL = 'deepseek-v4.1-flash'
_OPENCODE_GO_SESSION = __import__('hashlib').sha256(b'ccproject-command-center').hexdigest()


def _read_opencode_go_key() -> str | None:
    for name in ('OPENCODE_API_KEY', 'OPENCODE_GO_API_KEY'):
        v = os.environ.get(name, '').strip()
        if v:
            return v
    try:
        return open(f'{sources.CC}/.secrets/opencode_go_api_key.txt', encoding='utf-8').read().strip() or None
    except OSError:
        return None


_exhausted_models: set[str] = set()   # 本程序已回 429 的模型，不必再試


def _ai_chat(messages: list[dict], temperature: float = 0.3, timeout: int = 20) -> str:
    """Gemini 為主（免費額度），OpenCode Go（deepseek-v4.1-flash）當備援。"""
    attempts: list[tuple] = []
    try:
        gkey = open(_GEMINI_KEY_FILE, encoding='utf-8').read().strip()
    except OSError:
        gkey = ''
    if gkey:
        attempts += [(_GEMINI_URL, gkey, m, {'reasoning_effort': 'none'}) for m in _GEMINI_MODELS]
    go_key = _read_opencode_go_key()
    if go_key:
        attempts.append((_OPENCODE_GO_URL, go_key, _OPENCODE_GO_MODEL, {'__headers__': {'x-opencode-session': _OPENCODE_GO_SESSION}}))

    if not attempts:
        raise RuntimeError('沒有可用的 API 金鑰（Gemini／OpenCode Go 都讀不到）')

    last = None
    for url, key, model, extra in attempts:
        if model in _exhausted_models:
            continue
        extra = dict(extra)
        extra_headers = extra.pop('__headers__', {})
        try:
            res = httpx.post(
                url,
                json={'model': model, 'temperature': temperature, 'messages': messages, **extra},
                headers={'Authorization': f'Bearer {key}', **extra_headers},
                timeout=timeout,
            )
            res.raise_for_status()
            content = (res.json()['choices'][0]['message'].get('content') or '').strip()
            if not content:
                raise ValueError('模型回應為空')   # 200 但沒內容＝失敗
            return content
        except Exception as e:
            if '429' in str(e):
                _exhausted_models.add(model)
            last = e
            print(f'[ai] {model} 失敗：{str(e)[:80]}', flush=True)
    raise RuntimeError(f'所有模型都失敗：{last}')

_AUTH_USER, _AUTH_PASS = open(
    f'{sources.CC}/.secrets/command_center_auth.txt', encoding='utf-8'
).read().strip().split(':', 1)

# 一鍵登入用 token（給手機／Telegram 內建瀏覽器用：那些環境不彈 Basic Auth 輸入框）。
# 檔案不存在時 _TOKEN 為空字串，該路徑自動停用，只剩密碼登入。
COOKIE_NAME = 'cc_token'
COOKIE_MAX_AGE = 365 * 24 * 3600
_TOKEN_FILE = f'{sources.CC}/.secrets/command_center_token.txt'
_TOKEN = open(_TOKEN_FILE, encoding='utf-8').read().strip() if os.path.exists(_TOKEN_FILE) else ''


class BasicAuthMiddleware(BaseHTTPMiddleware):
    """經 Cloudflare Tunnel 暴露到外網時的最低限度保護（外流網址也連不進去）。"""

    async def dispatch(self, request: Request, call_next):
        if request.url.path == '/api/health':
            return await call_next(request)
        # 題庫練習（5380）免登入：只是選擇題練習，沒有任何個資或金鑰。
        # 手機要能直接開，不必每次輸入帳密或帶 ?k= token。
        if request.url.path.startswith('/svc/5380'):
            return await call_next(request)
        # 內網直連（非經 Cloudflare Tunnel 轉發）免登入，Tunnel 對外流量仍要密碼
        if 'cf-connecting-ip' not in request.headers:
            try:
                client_ip = ipaddress.ip_address(request.client.host)
                # 2026-12-11：Python 的 is_private 不含 100.64.0.0/10（Tailscale CGNAT），
                # 手機走 Tailscale 進來會被要求 Basic Auth。tailnet 本身已是驗證過的私有網路，
                # 一併視為已信任，免帳密。
                is_private_client = client_ip.is_private or client_ip in ipaddress.ip_network('100.64.0.0/10')
            except ValueError:
                is_private_client = False
            if is_private_client:
                return await call_next(request)
        if _TOKEN:
            # ?k=<token> 一鍵登入：先種 cookie 再 302 導回不帶 token 的網址，
            # 避免 token 留在網址列，或經 Referer 洩漏給頁面載入的外部資源。
            # 比對 bytes：compare_digest 對含非 ASCII 的 str 會直接 TypeError（曾讓 ?k=中文 回 500）
            if secrets.compare_digest(request.query_params.get('k', '').encode(), _TOKEN.encode()):
                url = request.url.remove_query_params('k')
                resp = RedirectResponse(f"{url.path}?{url.query}" if url.query else url.path,
                                        status_code=302)
                resp.set_cookie(COOKIE_NAME, _TOKEN, max_age=COOKIE_MAX_AGE,
                                httponly=True, samesite='lax', secure=True)
                return resp
            if secrets.compare_digest(request.cookies.get(COOKIE_NAME, '').encode(), _TOKEN.encode()):
                return await call_next(request)
        creds = await HTTPBasic(auto_error=False)(request)
        if not (isinstance(creds, HTTPBasicCredentials)
                and secrets.compare_digest(creds.username, _AUTH_USER)
                and secrets.compare_digest(creds.password, _AUTH_PASS)):
            return Response(status_code=401, headers={'WWW-Authenticate': 'Basic'})
        return await call_next(request)


app.add_middleware(BasicAuthMiddleware)


@app.middleware('http')
async def autofix_on_5xx(request, call_next):
    """任何 route 抛例外或回 5xx → 非同步叫 CC 修（cc_autofix.sh 有節流/鎖）。"""
    import traceback

    import autofix
    try:
        resp = await call_next(request)
    except Exception as e:
        autofix.report(f'cc_http:{request.method} {request.url.path}',
                       f'{type(e).__name__}: {e}\n{traceback.format_exc()[-900:]}')
        raise
    if resp.status_code >= 500:
        autofix.report(f'cc_http:{request.method} {request.url.path}',
                       f'HTTP {resp.status_code}')
    return resp


async def _proxy_to(port: int, path: str, request: Request) -> Response:
    if port not in PROXY_PORTS:
        raise HTTPException(404, '未知的服務 port')
    url = f'http://127.0.0.1:{port}/{path}'
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ('host', 'authorization')}
    body = await request.body()

    # 用 stream=True 邊收邊轉發，不整包緩衝在記憶體裡才回傳。
    # SSE（如 daily-stock-analysis 的 tasks/stream）等長連線用 client.request()
    # 整包等待會卡到逾時才吐資料，前端永遠看不到即時進度。
    client = httpx.AsyncClient(timeout=None, follow_redirects=False)
    try:
        req = client.build_request(
            request.method, url, params=request.query_params,
            headers=headers, content=body,
        )
        resp = await client.send(req, stream=True)
    except httpx.RequestError as e:
        await client.aclose()
        raise HTTPException(502, f'轉發到 :{port} 失敗：{e}')

    resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in _PROXY_HOP_HEADERS}
    location = resp_headers.get('location')
    if location:
        # 把後端服務自己的絕對網址改寫回 /svc/<port>/... ，避免瀏覽器直接連去 localhost（外網連不到）
        location = re.sub(rf'^https?://(127\.0\.0\.1|localhost):{port}', f'/svc/{port}', location)
        if location.startswith('/') and not location.startswith(f'/svc/{port}'):
            location = f'/svc/{port}{location}'
        resp_headers['location'] = location

    # HTML 頁面才需要整包讀進來塞「回主控台」按鈕；其他（JSON、SSE、檔案）照舊串流
    ctype = (resp.headers.get('content-type') or '').lower()
    if 'text/html' in ctype and resp.status_code == 200:
        try:
            raw = await resp.aread()
        finally:
            await resp.aclose()
            await client.aclose()
        body_html = _inject_home_nav(raw.decode('utf-8', 'replace'))
        resp_headers['content-type'] = 'text/html; charset=utf-8'
        return Response(content=body_html, status_code=resp.status_code, headers=resp_headers)

    async def _body_iterator():
        try:
            async for chunk in resp.aiter_bytes():
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()

    return StreamingResponse(_body_iterator(), status_code=resp.status_code, headers=resp_headers)


@app.api_route('/svc/{port}/{path:path}', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
async def svc_proxy(port: int, path: str, request: Request):
    return await _proxy_to(port, path, request)


@app.api_route('/svc/{port}', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
async def svc_proxy_root(port: int, request: Request):
    return await _proxy_to(port, '', request)


@app.get('/api/health')
def health(request: Request):
    """外部監控（Cloudflare Tunnel）直接打這支，回自己的狀態。但被代理頁面裡的前端
    也會用相對路徑打 /api/health，這時 Referer 帶 /svc/<port>/，要轉給該服務自己的
    health，不然畫面會一直顯示 command-center 的假結果，誤判成服務異常。"""
    m = re.search(r'/svc/(\d+)(?:/|$|\?)', request.headers.get('referer', ''))
    if m and int(m.group(1)) in PROXY_PORTS:
        return RedirectResponse(f'/svc/{m.group(1)}/api/health', status_code=307)
    return {'status': 'ok', 'service': 'command-center'}


@app.get('/swing-history', response_class=HTMLResponse)
def swing_history(request: Request):
    """隔日沖候選歷史命中率複查頁。"""
    return templates.TemplateResponse(request, 'swing_history.html', sources.swing_history())


@app.get('/paper', response_class=HTMLResponse)
def paper_page(request: Request):
    """規格策略模擬上線頁（2026-12-23 起）：SNR-A／金亨俊／完整海龜／共振／VWAP／SNR-B；舊四本到 /paper-old。"""
    path = '/Users/steven/CCProject/reports/spec-live.html'
    if os.path.exists(path):
        return FileResponse(path)
    return templates.TemplateResponse(request, 'paper.html', sources.paper())


@app.get('/paper-old', response_class=HTMLResponse)
def paper_old_page(request: Request):
    """舊四本模擬帳（突破20日高／52週新高／新高後陰線／策略共振）。"""
    return templates.TemplateResponse(request, 'paper.html', sources.paper())


@app.get('/api/paper/live')
def paper_live():
    """即時報價重算未實現損益（Shioaji snapshot，不寫回 paper_state）。"""
    return sources.paper_live()


@app.get('/daytrade-history', response_class=HTMLResponse)
def daytrade_history(request: Request):
    """當沖候選歷史命中率複查頁。"""
    return templates.TemplateResponse(request, 'daytrade_history.html', sources.daytrade_history())


@app.get('/ma-watchlist', response_class=HTMLResponse)
def ma_watchlist_page(request: Request):
    """均線監控追蹤標的編輯頁。"""
    return templates.TemplateResponse(request, 'ma_watchlist.html', {})


@app.get('/portfolio-holdings', response_class=HTMLResponse)
def portfolio_holdings_page(request: Request):
    """持倉新聞監控標的編輯頁。"""
    return templates.TemplateResponse(request, 'portfolio_holdings.html', {})


@app.get('/youtube-channels', response_class=HTMLResponse)
def youtube_channels_page(request: Request):
    """YouTube 追蹤頻道編輯頁。"""
    return templates.TemplateResponse(request, 'youtube_channels.html', {})


@app.get('/api/stock-lookup')
def stock_lookup(q: str = ''):
    """代號／名稱模糊查詢，轉發 shioaji-gateway /stock_search（編輯追蹤清單用）。"""
    if not q.strip():
        return {'results': []}
    try:
        r = httpx.get('http://127.0.0.1:5455/stock_search', params={'q': q}, timeout=5)
        return r.json()
    except Exception:
        return {'results': []}


@app.get('/market-dashboard')
def market_dashboard():
    """市場恐慌儀表板靜態報告（每日 07:30 由 market-dashboard 服務產生）。"""
    path = f'{sources.CC}/market-dashboard/index.html'
    if not os.path.exists(path):
        raise HTTPException(404, '市場恐慌儀表板尚未產生')
    return FileResponse(path)


@app.get('/tools/lotto649')
def tool_lotto649():
    path = f'{sources.CC}/lotto649/index.html'
    if not os.path.exists(path):
        raise HTTPException(404, '找不到 lotto649/index.html')
    return FileResponse(path)


@app.get('/tools/dan-koe-restart')
def tool_dan_koe_restart():
    path = f'{sources.CC}/dan-koe-restart/index.html'
    if not os.path.exists(path):
        raise HTTPException(404, '找不到 dan-koe-restart/index.html')
    return FileResponse(path)


@app.get('/reports/{name}')
def report_file(name: str):
    """~/CCProject/reports 下的報告，用瀏覽器開（file:// 在手機上會變純文字）。"""
    base = os.path.realpath(f'{sources.CC}/reports')
    path = os.path.realpath(os.path.join(base, name))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        raise HTTPException(404, '找不到報告')
    return FileResponse(path)


@app.get('/0050', response_class=HTMLResponse)
def backtest_0050_page(request: Request):
    """0050 回測頁（資料 backtest-0050/0050.db）。"""
    return templates.TemplateResponse(request, 'backtest_0050.html', {})


@app.get('/api/0050/backtest')
def api_0050_backtest(strategy: str = 'buyhold', start: str = None, end: str = None,
                      initial: float = 1_000_000, ma: int = 20, monthly: float = 10_000):
    """0050 回測（bt0050.py）：buyhold／dca／ma。"""
    try:
        return bt0050.run_backtest(strategy=strategy, start=start, end=end,
                                   initial=initial, ma=ma, monthly=monthly)
    except Exception as e:  # noqa: BLE001 - 參數錯誤回 JSON 給頁面顯示
        return {'ok': False, 'error': f'{type(e).__name__}: {e}'}


@app.get('/api/signals/{name}')
def signals(name: str):
    fn = sources.SIGNALS.get(name)
    if fn is None:
        raise HTTPException(404, f'unknown signal: {name}')
    return fn()


@app.get('/api/portfolio')
def portfolio():
    return sources.portfolio()


@app.get('/api/health-all')
def health_all():
    return sources.health_all()


@app.get('/api/life/skilltree')
def life_skilltree():
    return sources.skilltree()


@app.get('/api/life/sim-invest')
def life_sim_invest():
    return sources.sim_invest()


@app.get('/api/life/market-analysis')
def life_market_analysis():
    return sources.market_analysis()


@app.get('/api/life/daily-stock-analysis')
def life_daily_stock_analysis():
    return sources.daily_stock_analysis()


@app.get('/api/life/guru-tracker')
def life_guru_tracker():
    return sources.guru_tracker()


@app.get('/api/life/market-cycle')
def life_market_cycle():
    return sources.market_cycle()


@app.get('/api/life/foreign-return')
def life_foreign_return():
    return sources.foreign_return()


@app.get('/api/life/learn-system')
def life_learn_system():
    return sources.learn_system()


@app.get('/api/life/orchestrator')
def life_orchestrator():
    return sources.orchestrator()


@app.get('/api/life/youtube-channels')
def life_youtube_channels():
    """YouTube 追蹤狀態：頻道數、當日抓到幾部、最近一次摘要時間。"""
    try:
        with open(_YT_CHANNELS_FILE, encoding='utf-8') as f:
            n_channels = len(json.load(f).get('channels', []))
    except (FileNotFoundError, json.JSONDecodeError):
        n_channels = 0

    today = datetime.now().strftime('%Y-%m-%d')
    day_dir = f'{_YT_DIR}/summaries/{today}'
    n_today, latest = 0, ''
    if os.path.isdir(day_dir):
        files = [f for f in os.listdir(day_dir)
                 if f.endswith('.txt') and 'transcript' not in f]
        n_today = len(files)
        if files:
            newest = max(os.path.getmtime(os.path.join(day_dir, f)) for f in files)
            latest = datetime.fromtimestamp(newest).strftime('%m-%d %H:%M')

    return {'ok': True, 'updated': datetime.now().strftime('%H:%M'),
            'data': {'channels': n_channels, 'today': n_today,
                     'latest': latest, 'date': today}}


@app.get('/api/route/plan')
def route_plan(dest: str, arrive: str, origin: str = '', day: str = '', buffer: int = 10):
    """大眾運輸路線查詢（出發地預設住家）。同步查詢約 3-5 秒，故不進 60 秒輪詢。"""
    return route_planner.plan(origin=origin, dest=dest, arrive=arrive,
                              day=day or None, buffer_min=buffer)


@app.get('/api/jobs')
def jobs_list():
    return jobs_mod.list_jobs()


@app.post('/api/jobs/{jid}/run')
def jobs_run(jid: str):
    try:
        return jobs_mod.run(jid)
    except KeyError:
        raise HTTPException(404, f'unknown job: {jid}')


@app.post('/api/jobs/{jid}/stop')
def jobs_stop(jid: str):
    try:
        return jobs_mod.stop(jid)
    except KeyError:
        raise HTTPException(404, f'unknown job: {jid}')


@app.get('/api/jobs/{jid}/status')
def jobs_status(jid: str):
    try:
        return jobs_mod.status(jid)
    except KeyError:
        raise HTTPException(404, f'unknown job: {jid}')


# ── Bonsai 27B 本地模型控制（只允許本機回環；指令寫死在 bonsai.py）──────────
def _bonsai_guard(request: Request):
    if not bonsai_mod.is_local(request.client.host):
        raise HTTPException(403, '僅限本機操作')


@app.get('/api/bonsai/status')
def bonsai_status(request: Request):
    _bonsai_guard(request)
    return bonsai_mod.status()


@app.post('/api/bonsai/start')
def bonsai_start(request: Request):
    _bonsai_guard(request)
    return bonsai_mod.start()


@app.post('/api/bonsai/stop')
def bonsai_stop(request: Request):
    _bonsai_guard(request)
    return bonsai_mod.stop()


# ── DeepSeek V4 Pro 越獄版 本地模型控制（只允許本機回環；指令寫死在 deepseek_pro.py）──
def _deepseek_pro_guard(request: Request):
    if not deepseek_pro_mod.is_local(request.client.host):
        raise HTTPException(403, '僅限本機操作')


@app.get('/api/deepseek-pro/status')
def deepseek_pro_status(request: Request):
    _deepseek_pro_guard(request)
    return deepseek_pro_mod.status()


@app.post('/api/deepseek-pro/start')
def deepseek_pro_start(request: Request):
    _deepseek_pro_guard(request)
    return deepseek_pro_mod.start()


@app.post('/api/deepseek-pro/stop')
def deepseek_pro_stop(request: Request):
    _deepseek_pro_guard(request)
    return deepseek_pro_mod.stop()


@app.get('/api/stock/{symbol}')
def stock_query(symbol: str):
    if not (symbol.isdigit() and 4 <= len(symbol) <= 6):
        raise HTTPException(400, 'invalid symbol')
    return sources.stock_query(symbol)


@app.get('/api/support/{symbol}')
def support_query(symbol: str):
    if not (symbol.isdigit() and 4 <= len(symbol) <= 6):
        raise HTTPException(400, 'invalid symbol')
    return sources.support(symbol)


class CardOrder(BaseModel):
    key: str
    ids: list[str]


@app.get('/api/card-order')
def get_card_order():
    try:
        with open(_CARD_ORDER_FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


@app.post('/api/card-order')
def set_card_order(req: CardOrder):
    if req.key not in ('signals', 'life', 'tools', 'blocks', 'local-models'):
        raise HTTPException(400, f'unknown key: {req.key}')
    data = {}
    try:
        with open(_CARD_ORDER_FILE, encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        pass
    data[req.key] = [str(x) for x in req.ids][:300]
    tmp = _CARD_ORDER_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _CARD_ORDER_FILE)
    return {'ok': True}


def _read_plants():
    """檔案不存在當空清單；存在但壞掉時要拋錯，免得新增時把整份盆栽資料覆蓋掉。"""
    try:
        with open(_PLANTS_FILE, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    if not isinstance(data, list):
        raise ValueError('plants.json 格式不是陣列')
    return data


def _write_plants(plants):
    tmp = _PLANTS_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(plants, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, _PLANTS_FILE)


def _save_plant_photo(plant_id, upload):
    """檔名由系統產生（plant_id + 白名單副檔名），不吃使用者給的路徑。"""
    ext = os.path.splitext(upload.filename or '')[1].lower()
    if ext == '.jpeg':
        ext = '.jpg'
    if ext not in _PHOTO_EXTS:
        raise HTTPException(400, f'不支援的圖片格式「{ext or "未知"}」，可用 jpg/png/webp/gif')
    too_big = f'照片超過 {_PHOTO_MAX_BYTES // (1024 * 1024)}MB'
    if upload.size and upload.size > _PHOTO_MAX_BYTES:
        raise HTTPException(400, too_big)
    data = upload.file.read()
    if not data:
        raise HTTPException(400, '照片檔是空的')
    if len(data) > _PHOTO_MAX_BYTES:
        raise HTTPException(400, too_big)
    os.makedirs(_PLANTS_PHOTOS, exist_ok=True)
    filename = f'{plant_id}{ext}'
    with open(os.path.join(_PLANTS_PHOTOS, filename), 'wb') as f:
        f.write(data)
    return f'photos/{filename}'


def _drop_own_photo(plant_id, old_path, new_path):
    """只刪本服務自己產生的 photos/{plant_id}.ext；手動命名（可能被共用）的一律不動。"""
    if not old_path or old_path == new_path:
        return
    if os.path.dirname(old_path) != 'photos':
        return
    if os.path.splitext(os.path.basename(old_path))[0] != plant_id:
        return
    try:
        os.remove(os.path.join(_PLANTS_DIR, old_path))
    except OSError:
        pass


def _clean_plant_fields(name, water_type, category, traits, light, water, notes):
    name = name.strip()
    if not name:
        raise HTTPException(400, '名稱不可空白')
    if len(name) > 100:
        raise HTTPException(400, '名稱過長')
    if water_type not in ('dry', 'moist'):
        raise HTTPException(400, f'unknown water_type: {water_type}')
    fields = {'name': name, 'water_type': water_type, 'category': category,
              'traits': traits, 'light': light, 'water': water, 'notes': notes}
    for key, value in fields.items():
        if len(value) > 1000:
            raise HTTPException(400, f'{key} 過長')
    return fields


class PlantSuggestion(BaseModel):
    name: str


def _strip_json_fence(text):
    text = text.strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[1] if '\n' in text else ''
    return text.rsplit('```', 1)[0].strip()


@app.get('/api/balcony-plants')
def list_plants():
    return _read_plants()


@app.post('/api/balcony-plants/suggest')
def suggest_plant(req: PlantSuggestion):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, '名稱不可空白')
    prompt = (
        f'植物名稱：{name}\n'
        '只輸出 JSON，不要其他文字或 markdown，欄位：'
        'water_type（只能是 dry 或 moist）、category、traits、light、water、notes。\n'
        'water_type 判斷這植物偏耐旱(dry)還是喜濕(moist)。'
        '每個文字欄位 40-80 字繁體中文，針對台灣氣候的陽台盆栽寫照護重點。'
    )
    try:
        content = _ai_chat([
            {'role': 'system', 'content': '你是台灣園藝顧問，回答務實、具體。'},
            {'role': 'user', 'content': prompt},
        ])
    except Exception as e:
        raise HTTPException(502, f'AI 產生失敗：{e}')
    try:
        data = json.loads(_strip_json_fence(content))
    except ValueError:
        raise HTTPException(502, 'AI 回傳格式無法解析')
    out = {k: str(data.get(k, '')).strip() for k in
           ('water_type', 'category', 'traits', 'light', 'water', 'notes')}
    if out['water_type'] not in ('dry', 'moist'):
        out['water_type'] = 'moist'
    return out


@app.post('/api/balcony-plants')
def add_plant(
    name: str = Form(...),
    water_type: str = Form(...),
    category: str = Form(''),
    traits: str = Form(''),
    light: str = Form(''),
    water: str = Form(''),
    notes: str = Form(''),
    photo: UploadFile | None = File(None),
):
    fields = _clean_plant_fields(name, water_type, category, traits, light, water, notes)
    plants = _read_plants()
    plant_id = f'p{int(time.time() * 1000)}'
    photo_path = _save_plant_photo(plant_id, photo) if photo and photo.filename else ''
    plant = {**fields, 'id': plant_id, 'photo': photo_path}
    plants.append(plant)
    _write_plants(plants)
    return plant


@app.put('/api/balcony-plants/{plant_id}')
def update_plant(
    plant_id: str,
    name: str = Form(...),
    water_type: str = Form(...),
    category: str = Form(''),
    traits: str = Form(''),
    light: str = Form(''),
    water: str = Form(''),
    notes: str = Form(''),
    photo: UploadFile | None = File(None),
):
    fields = _clean_plant_fields(name, water_type, category, traits, light, water, notes)
    plants = _read_plants()
    target = next((p for p in plants if p.get('id') == plant_id), None)
    if target is None:
        raise HTTPException(404, f'plant not found: {plant_id}')
    if photo and photo.filename:
        old_path = target.get('photo', '')
        target['photo'] = _save_plant_photo(plant_id, photo)
        _drop_own_photo(plant_id, old_path, target['photo'])
    target.update(fields)
    _write_plants(plants)
    return target


@app.delete('/api/balcony-plants/{plant_id}')
def delete_plant(plant_id: str):
    plants = _read_plants()
    remaining = [p for p in plants if p.get('id') != plant_id]
    if len(remaining) == len(plants):
        raise HTTPException(404, f'plant not found: {plant_id}')
    _write_plants(remaining)
    return {'ok': True, 'removed': plant_id}


class WatchlistStock(BaseModel):
    code: str
    name: str
    exchange: str = 'TSE'


class MaWatchlist(BaseModel):
    stocks: list[WatchlistStock]


@app.get('/api/ma-watchlist')
def get_ma_watchlist():
    try:
        with open(_MA_WATCHLIST_FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'stocks': []}


@app.post('/api/ma-watchlist')
def set_ma_watchlist(req: MaWatchlist):
    if not req.stocks:
        raise HTTPException(400, '追蹤清單不可為空（要暫停監控請停用排程）')
    if len(req.stocks) > 50:
        raise HTTPException(400, '追蹤清單最多 50 支')
    stocks, seen = [], set()
    for s in req.stocks:
        code = s.code.strip()
        # 用 [0-9] 而非 \d：後者含全形與阿拉伯-印度數字，會寫進查無資料的代號
        if not re.fullmatch(r'[0-9]{4}', code) or code in seen:
            raise HTTPException(400, f'無效或重複的股票代號：{code}')
        seen.add(code)
        stocks.append({
            'code': code,
            'name': s.name.strip()[:40] or code,
            'exchange': s.exchange if s.exchange in ('TSE', 'OTC') else 'TSE',
        })
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(_MA_WATCHLIST_FILE), suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump({'stocks': stocks}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _MA_WATCHLIST_FILE)
    sources.invalidate_ma_names_cache()
    return {'ok': True, 'stocks': stocks}


class YouTubeChannel(BaseModel):
    url: str


class YouTubeChannels(BaseModel):
    channels: list[YouTubeChannel]


# /@handle。handle 允許 Unicode（日文假名、中文等），故只排除斜線與空白。
# 前端 youtube_channels.html 用同一條規則，避免前端過關、後端卻回 400。
_YT_CHANNEL_RE = re.compile(r'https://www\.youtube\.com/@[^/\s]+$')


def _load_yt_channel_ids() -> dict:
    if os.path.exists(_YT_CHANNEL_IDS_FILE):
        try:
            with open(_YT_CHANNEL_IDS_FILE, encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}
    return {}


def _resolve_channel_ids(urls: list, total_timeout: int = 120) -> dict:
    """用 yt-dlp 解析新頻道的 channel ID 與名稱，回傳 {url: {id, name}}。

    有 ID 才能走較快的 RSS 路徑。解析失敗就略過——youtube_monitor 會自動
    fallback 到較慢的 yt-dlp 抓法，不會因此壞掉。整批設總時限，避免一次
    新增多個頻道時把 HTTP 請求拖到反向代理逾時。
    """
    out = {}
    deadline = time.monotonic() + total_timeout
    for url in urls:
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            break
        try:
            r = subprocess.run(
                ['yt-dlp', '--playlist-items', '1', '--no-warnings',
                 '--print', '%(channel_id)s|%(channel)s', url],
                capture_output=True, text=True, timeout=min(60, remaining))
        except (subprocess.TimeoutExpired, OSError):
            continue
        lines = (r.stdout or '').strip().splitlines()
        if r.returncode == 0 and lines:
            cid, _, name = lines[0].partition('|')
            if cid.startswith('UC'):
                out[url] = {'id': cid, 'name': name.strip()}
    return out


def _write_yt_json(path: str, data: dict):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


@app.get('/api/youtube-channels')
def get_youtube_channels():
    """YouTube 追蹤頻道清單。"""
    try:
        with open(_YT_CHANNELS_FILE, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return {'channels': []}
    except json.JSONDecodeError as e:
        # 不吞成空清單：否則使用者看到空畫面一按儲存，就真的把清單清掉了
        raise HTTPException(500, f'頻道清單設定檔格式錯誤：{e}')
    if not isinstance(data, dict) or not isinstance(data.get('channels'), list):
        raise HTTPException(500, '頻道清單設定檔格式錯誤：最外層應為 {"channels": [...]}')
    return {'channels': data['channels']}


@app.post('/api/youtube-channels')
def set_youtube_channels(req: YouTubeChannels):
    if not req.channels:
        raise HTTPException(400, '頻道清單不可為空（要暫停監控請停用排程）')
    if len(req.channels) > 100:
        raise HTTPException(400, '頻道清單最多 100 個')

    ids = _load_yt_channel_ids()
    channels, seen = [], set()
    for c in req.channels:
        url = c.url.strip().rstrip('/')
        if not _YT_CHANNEL_RE.fullmatch(url):
            raise HTTPException(400, f'不是有效的 YouTube 頻道網址：{url}')
        if url.lower() in seen:   # YouTube handle 大小寫不敏感（@It-Coffee 等同 @it-coffee）
            raise HTTPException(400, f'頻道重複：{url}')
        seen.add(url.lower())
        channels.append({'url': url, 'name': ids.get(url, {}).get('name', '')})

    # 新頻道當場用 yt-dlp 解析 channel ID（有 ID 才能走較快的 RSS 路徑）
    unknown = [c['url'] for c in channels if c['url'] not in ids]
    resolved = _resolve_channel_ids(unknown) if unknown else {}
    if resolved:
        for c in channels:
            if c['url'] in resolved:
                c['name'] = resolved[c['url']]['name'] or c['name']
        ids.update(resolved)
        _write_yt_json(_YT_CHANNEL_IDS_FILE, ids)

    _write_yt_json(_YT_CHANNELS_FILE, {'channels': channels})
    return {'ok': True, 'channels': channels, 'resolved': len(resolved)}


class HoldingItem(BaseModel):
    code: str
    name: str
    locale: str = 'en-US'
    individual: bool = False
    queries: list[str]


class PortfolioHoldings(BaseModel):
    tw: list[HoldingItem]
    us: list[HoldingItem]


def _norm_holdings(items: list[HoldingItem], keep_individual: bool) -> list[dict]:
    """驗證並正規化單一清單，回傳要寫入設定檔的結構。"""
    out, seen = [], set()
    for it in items:
        code = it.code.strip()
        if not code:
            raise HTTPException(400, '有標的的代號是空的')
        if code in seen:
            raise HTTPException(400, f'代號重複：{code}')
        seen.add(code)
        if it.locale not in ('en-US', 'zh-TW'):
            raise HTTPException(400, f'{code} 的地區設定無效：{it.locale}')
        queries = [q.strip() for q in it.queries if q.strip()]
        if not queries or len(queries) > 5:
            raise HTTPException(400, f'{code} 的關鍵字需 1～5 組')
        row = {'code': code, 'name': it.name.strip()[:40] or code, 'locale': it.locale}
        if keep_individual:
            row['individual'] = it.individual
        row['queries'] = queries
        out.append(row)
    return out


@app.get('/api/portfolio-holdings')
def get_portfolio_holdings():
    """持倉新聞監控的標的清單。"""
    try:
        with open(_HOLDINGS_FILE, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {'tw': [], 'us': []}
    except json.JSONDecodeError as e:
        # 不吞成空清單：否則使用者看到空畫面一按儲存，就真的把清單清掉了
        raise HTTPException(500, f'標的清單設定檔格式錯誤：{e}')


@app.post('/api/portfolio-holdings')
def set_portfolio_holdings(req: PortfolioHoldings):
    if not req.tw and not req.us:
        raise HTTPException(400, '台股與美股清單不可同時為空')
    if len(req.tw) > 50 or len(req.us) > 50:
        raise HTTPException(400, '單一清單最多 50 檔')
    data = {'tw': _norm_holdings(req.tw, True), 'us': _norm_holdings(req.us, False)}
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(_HOLDINGS_FILE), suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, _HOLDINGS_FILE)
    return {'ok': True}


class ProbeRequest(BaseModel):
    queries: list[str]


@app.post('/api/portfolio-test')
def portfolio_test(req: ProbeRequest):
    """試抓一組關鍵字在兩個地區各有幾則新聞（呼叫 portfolio-news 的 probe 子命令）。"""
    queries = [q.strip() for q in req.queries if q.strip()]
    if not queries or len(queries) > 5:
        raise HTTPException(400, '關鍵字需 1～5 組')
    try:
        proc = subprocess.run(
            [*_HOLDINGS_PROBE, 'probe'],
            input=json.dumps({'queries': queries}),
            capture_output=True, text=True, timeout=90,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, '抓取逾時，請稍後再試')
    if proc.returncode != 0:
        raise HTTPException(500, f'抓取失敗：{proc.stderr.strip()[-300:]}')
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise HTTPException(500, '抓取結果格式錯誤')


@app.get('/api/automations')
def automations_list():
    """列出已設定的自動/跟蹤任務（~/Library/LaunchAgents/com.steven.*）。"""
    import glob
    import plistlib

    WDAY = {0: '日', 1: '一', 2: '二', 3: '三', 4: '四', 5: '五', 6: '六', 7: '日'}

    def fmt_cal_one(d):
        if not isinstance(d, dict):
            return str(d)
        wd = d.get('Weekday')
        h = d.get('Hour')
        m = d.get('Minute')
        dom = d.get('Day')
        mon = d.get('Month')
        bits = []
        if wd is not None:
            bits.append('週' + WDAY.get(int(wd), str(wd)))
        if mon is not None:
            bits.append(f'{mon}月')
        if dom is not None:
            bits.append(f'{dom}日')
        if h is not None and m is not None:
            bits.append(f"{int(h):02d}:{int(m):02d}")
        elif h is not None:
            bits.append(f"{int(h):02d}:00")
        elif m is not None:
            bits.append(f"每小時 {int(m):02d}分")
        return ' '.join(bits) if bits else str(d)

    def fmt_cal(v):
        if v is None:
            return None
        if isinstance(v, list):
            parts = [fmt_cal_one(x) for x in v]
            if len(parts) > 8:
                return '；'.join(parts[:8]) + f' …等{len(parts)}次'
            return '；'.join(parts)
        return fmt_cal_one(v)

    def fmt_interval(sec):
        if not sec:
            return None
        try:
            sec = int(sec)
        except Exception:
            return str(sec)
        if sec % 3600 == 0:
            return f'每 {sec // 3600} 小時'
        if sec % 60 == 0:
            return f'每 {sec // 60} 分鐘'
        return f'每 {sec} 秒'

    def kind_of(p):
        if p.get('KeepAlive'):
            return 'keepalive', '常駐/監控'
        if p.get('StartInterval'):
            return 'interval', '間隔執行'
        if p.get('StartCalendarInterval'):
            return 'scheduled', '排程'
        if p.get('RunAtLoad'):
            return 'runAtLoad', '載入時啟動'
        return 'manual', '手動'

    def sched_of(p):
        if p.get('StartCalendarInterval'):
            return fmt_cal(p['StartCalendarInterval'])
        if p.get('StartInterval'):
            return fmt_interval(p['StartInterval'])
        if p.get('RunAtLoad'):
            return '載入/開機時啟動'
        return '—'

    descs = {
        'com.steven.abacus-sanitizer': 'Abacus API 代理與淨化服務，過濾並整理請求/回應內容。',
        'com.steven.agent-orchestrator-bot': 'Agent Orchestrator 的 Telegram 機器人介面，接收與回覆指令。',
        'com.steven.agent-orchestrator-daemon': 'Agent Orchestrator 背景守護程序，負責排程與執行任務。',
        'com.steven.ai-broadcast': 'AI 廣播 Web 服務，可將同一訊息同步送給多個 AI。',
        'com.steven.auto-investigate-logs': '每小時掃描服務日誌，發現新錯誤時自動觸發 Claude 診斷修復並通知。',
        'com.steven.bd-monitor': '每日監控 94i.in 論壇新 4K 資源並推播 Telegram 通知。',
        'com.steven.brain7-tunnel': 'Brain7 連線隧道監管服務，維持遠端連線可用。',
        'com.steven.caffeine': '使用 caffeinate 防止 Mac 進入睡眠，維持服務常駐運作。',
        'com.steven.chip-tracker-updater': '定時更新籌碼追蹤資料（法人/籌碼面資訊）。',
        'com.steven.chip-tracker': '籌碼追蹤 Web 服務，提供籌碼資料查詢介面。',
        'com.steven.claude-cycle-monitor': '監控 Claude 使用週期/額度狀態並回報。',
        'com.steven.claude-remote': 'Claude 遠端連線監管服務，確保遠端存取穩定。',
        'com.steven.command-center-tunnel': '指揮中心對外 Cloudflare Tunnel，提供外網存取入口。',
        'com.steven.command-center': 'AI 指揮中心儀表板 Web 服務（本頁後端）。',
        'com.steven.controller-media-ui': '手把媒體控制的設定 Web 介面（按鍵映射與狀態）。',
        'com.steven.controller-media': '藍牙手把控制 Mac 媒體/瀏覽器操作的常駐服務。',
        'com.steven.daily-stock-analysis': '每日個股分析 Web 介面服務（僅 WebUI 模式）。',
        'com.steven.dashboard': '個人儀表板 Web 服務，彙整日常資訊。',
        'com.steven.daytrade-replay': '當沖行情回放/重播工具 Web 服務。',
        'com.steven.daytrade-sim': '當沖模擬練習 Web 服務，搭配即時報價情境操作。',
        'com.steven.dotfiles-sync': '定時同步 dotfiles 設定檔，維持多環境一致。',
        'com.steven.edible-plants-api': '台灣可食植物資料 API 服務。',
        'com.steven.gdrive-sort': '每日巡邏 Google 雲端硬碟根目錄，將散檔自動歸類到對應資料夾。',
        'com.steven.gdrive-sync-diagnose-oneshot': '排程執行 Google Drive 同步診斷的一次性檢查任務。',
        'com.steven.guru-tracker-updater': '定時更新投資大師/名人持股追蹤資料。',
        'com.steven.guru-tracker': '投資大師持股追蹤 Web 服務。',
        'com.steven.intraday-monitor': '盤中主力/資金監控，於交易時段追蹤並發送提醒。',
        'com.steven.jev-compaction-abacus': 'JEV compaction proxy（Abacus 路徑）常駐轉發服務。',
        'com.steven.jev-compaction': 'JEV compaction proxy 常駐轉發服務。',
        'com.steven.last30days-web': 'Last 30 Days 近期資訊彙整的 Web 介面。',
        'com.steven.learn-system': '學習系統 Web 服務，提供題庫與學習進度功能。',
        'com.steven.lost-pet-resolver': '每日檢查走失寵物通報後續狀態/結案情形。',
        'com.steven.lost-pet-tracker': '每日追蹤與彙整走失寵物通報資訊。',
        'com.steven.mac-cleanup': '定時執行 Mac 系統清理腳本，釋放空間與維護環境。',
        'com.steven.mac-mute-midnight': '每日午夜自動將系統音量調低。',
        'com.steven.market-analysis': '市場分析 Web 服務，提供市場面資料與分析檢視。',
        'com.steven.market-cycle-chart': '市場週期圖表 Web 服務。',
        'com.steven.market-dashboard': '重建市場恐慌/情緒儀表板資料與頁面內容。',
        'com.steven.morning-volume': '每日早上自動將系統音量調整到預設值。',
        'com.steven.news-analyzer': '新聞分析 Web 服務，整理與分析新聞內容。',
        'com.steven.nightly-check': '每日夜間執行系統/任務健康檢查。',
        'com.steven.nightly-sync': '每日夜間自動同步專案變更（commit/push 與同步腳本）。',
        'com.steven.obsidian-ingest': '定時將外部資料匯入 Obsidian 筆記庫。',
        'com.steven.oracle-a1-grab': '持續嘗試申請/搶佔 Oracle Cloud A1 實例資源。',
        'com.steven.oracle-daily-report': '產生 Oracle 相關狀態的每日報告。',
        'com.steven.plant-quiz': '植物辨識/知識測驗 Web 服務。',
        'com.steven.portfolio-monitor': '提供投資組合監控頁面的本機靜態檔案伺服器。',
        'com.steven.portfolio-news-tw': '每個交易日早上推播台股持倉相關新聞摘要。',
        'com.steven.portfolio-news-us': '每日推播美股持倉相關新聞摘要。',
        'com.steven.pullback-buy-screener': '拉回買點篩選器 Web 服務。',
        'com.steven.pullback-daily-scan': '每日收盤後執行拉回買點掃描任務。',
        'com.steven.quiz-system': '通用測驗系統 Web 服務。',
        'com.steven.shioaji-gateway': 'Shioaji 行情/下單閘道服務，供其他工具串接使用。',
        'com.steven.sim-invest-daily': '模擬投資每日例行運算與更新任務。',
        'com.steven.sim-invest': '模擬投資 Web 服務與介面。',
        'com.steven.skill-tree': '技能樹 Web 服務，呈現技能/學習進度。',
        'com.steven.stock-analyzer': '個股分析 Web 服務。',
        'com.steven.stock-screener-ai': 'AI 選股篩選器 Web 服務。',
        'com.steven.tg-claude': 'Telegram 上的 Claude 機器人服務。',
        'com.steven.thinking-proxy': '（已停用）原 DeepSeek thinking 代理；LLM 呼叫已改走 OpenCode Go deepseek-v4.1-flash。',
        'com.steven.thread-summarizer': '定時彙整與摘要討論串/對話內容。',
        'com.steven.transcribe': '語音轉逐字稿 Web 服務，支援本機音檔轉錄。',
        'com.steven.triz-solver': 'TRIZ 解題助手 Web 服務，提供矛盾矩陣查表與建議。',
        'com.steven.voice-ideas-report': '整理語音想法並產生報告的定時任務。',
        'com.steven.volume.night': '每晚自動將系統音量調整到指定值。',
        'com.steven.vshape-dashboard': 'V 型反轉儀表板 Web 服務。',
        'com.steven.youtube-monitor': '監控 YouTube 頻道更新並發送通知。',
    }

    loaded = {}
    try:
        out = subprocess.run(['launchctl', 'list'], capture_output=True, text=True, timeout=15).stdout
        for line in out.splitlines()[1:]:
            parts = line.split('\t')
            if len(parts) >= 3:
                pid, status, label = parts[0].strip(), parts[1].strip(), parts[2].strip()
                loaded[label] = {'pid': pid, 'exit': status}
    except Exception:
        pass

    la = os.path.expanduser('~/Library/LaunchAgents')
    items = []
    for path in sorted(glob.glob(os.path.join(la, 'com.steven.*.plist'))):
        base = os.path.basename(path)
        if '.bak' in base or base.endswith('~'):
            continue
        try:
            with open(path, 'rb') as f:
                p = plistlib.load(f)
        except Exception:
            continue
        label = p.get('Label') or base.replace('.plist', '')
        st = loaded.get(label)
        pid = st['pid'] if st else None
        active = bool(pid and pid.lstrip('-').isdigit() and int(pid) > 0)
        kind, kind_label = kind_of(p)
        log = p.get('StandardOutPath') or p.get('StandardErrorPath') or ''
        prog = p.get('ProgramArguments') or ([p.get('Program')] if p.get('Program') else [])
        cmd = ' '.join(str(x) for x in prog) if prog else ''
        if len(cmd) > 160:
            cmd = cmd[:157] + '…'
        items.append({
            'label': label,
            'name': label.removeprefix('com.steven.'),
            'desc': descs.get(label, f"{label.removeprefix('com.steven.')} 自動/跟蹤任務。"),
            'kind': kind,
            'kind_label': kind_label,
            'schedule': sched_of(p) or '—',
            'loaded': label in loaded,
            'active': active,
            'pid': int(pid) if active else None,
            'exit': st['exit'] if st and st.get('exit') not in (None, '', '0') else (st['exit'] if st else None),
            'runAtLoad': bool(p.get('RunAtLoad')),
            'keepAlive': bool(p.get('KeepAlive')),
            'log': log,
            'cmd': cmd,
        })

    order = {'keepalive': 0, 'interval': 1, 'scheduled': 2, 'runAtLoad': 3, 'manual': 4}
    items.sort(key=lambda x: (order.get(x['kind'], 9), x['label']))
    summary = {
        'total': len(items),
        'loaded': sum(1 for x in items if x['loaded']),
        'active': sum(1 for x in items if x['active']),
        'keepalive': sum(1 for x in items if x['kind'] == 'keepalive'),
        'scheduled': sum(1 for x in items if x['kind'] == 'scheduled'),
        'interval': sum(1 for x in items if x['kind'] == 'interval'),
    }
    return {'summary': summary, 'items': items}


class ChatRequest(BaseModel):
    prompt: str


@app.post('/api/chat')
def chat(req: ChatRequest):
    if not req.prompt.strip():
        raise HTTPException(400, 'empty prompt')
    return StreamingResponse(agent_mod.chat_stream(req.prompt.strip()),
                             media_type='text/event-stream')


@app.get('/', response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, 'index.html')


@app.api_route('/{full_path:path}', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
async def svc_proxy_fallback(full_path: str, request: Request):
    """被代理頁面裡的根相對連結／資源路徑（如 /rabbit、/static/x.css）不會帶 /svc/<port> 前綴，
    靠 Referer 找出它是從哪個服務頁面來的。用 307 導回 /svc/<port>/... ，讓網址列與後續
    Referer 都留在代理路徑下，下一層連結才不會跟丟。找不到來源就照常 404。"""
    m = re.search(r'/svc/(\d+)(?:/|$|\?)', request.headers.get('referer', ''))
    if m and int(m.group(1)) in PROXY_PORTS:
        target = f"/svc/{m.group(1)}/{full_path}"
        if request.url.query:
            target += f"?{request.url.query}"
        return RedirectResponse(target, status_code=307)
    raise HTTPException(404, 'not found')


if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=5950)
