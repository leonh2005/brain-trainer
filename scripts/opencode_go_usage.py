#!/usr/bin/env python3
"""OpenCode Go 方案月用量監測：月用量達 50% 推 Telegram（75/90/100% 也各推一次）。

資料來源：opencode.ai console 的 `/console/api/go/status` → `access.meters.month`
（需要 Firefox 已登入 console 的 __Host-console_session cookie；每次直接讀
Firefox cookies.sqlite，所以只要 Firefox 保持登入就能跑）。
排程：LaunchAgent com.steven.opencode-go-usage，每 30 分鐘執行一次。

session 過期（API 401/403 或讀不到 cookie）時：用 Playwright 開 console 的 Go 頁
（被導去登入頁就用 Firefox 的 Google cookie 點「Continue with Google」自動登入），
截圖存 logs/opencode_go_usage_fallback.png，並從頁面內 fetch 同一個 API 取數字；
新拿到的 session cookie 存到 ~/CCProject/.secrets/opencode_console_session.txt 供下次先用。
推播若走備援（截圖）會附上該截圖。

用法：
  python3 scripts/opencode_go_usage.py            # 正常檢查（必要時推播 + 寫狀態）
  python3 scripts/opencode_go_usage.py --dry-run  # 只印結果，不推播、不寫狀態
  python3 scripts/opencode_go_usage.py --test     # 推一則目前用量到 Telegram 驗證
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
ORG_ID = "org_01M5MRDFPY7HHHW6DH7EDG817E"
STATUS_URL = "https://opencode.ai/console/api/go/status"
CONSOLE_URL = f"https://opencode.ai/console/{ORG_ID}/go"
FIREFOX_PROFILES = HOME / "Library/Application Support/Firefox/Profiles"
COOKIE_NAME = "__Host-console_session"
SESSION_FILE = HOME / "CCProject/.secrets/opencode_console_session.txt"
STATE = HOME / ".local/share/opencode_go_usage_state.json"
TOKEN_FILE = HOME / "CCProject/.secrets/telegram_token.txt"
CHAT_ID = "7556217543"
LOG = HOME / "CCProject/logs/opencode_go_usage.log"
FALLBACK_SHOT = HOME / "CCProject/logs/opencode_go_usage_fallback.png"
GOOGLE_ACCOUNT = "leonh2005@gmail.com"
TZ = ZoneInfo("Asia/Taipei")
THRESHOLDS = (50, 75, 90, 100)  # 月用量百分比門檻，每期各推一次
AUTH_ALERT_COOLDOWN = 24 * 3600  # session 失效提醒最多一天一次
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) "
    "Gecko/20100101 Firefox/140.0"
)


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"[{datetime.now(TZ):%Y-%m-%d %H:%M:%S}] {msg}\n")


def telegram(text: str) -> bool:
    token = TOKEN_FILE.read_text().strip()
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=data
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as exc:  # 網路問題不讓排程爆掉
        log(f"telegram 失敗：{exc!r}")
        return False


def telegram_photo(path: Path, caption: str) -> bool:
    """傳截圖＋說明（sendPhoto）；失敗就退回純文字。"""
    token = TOKEN_FILE.read_text().strip()
    try:
        import requests

        with open(path, "rb") as fh:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": CHAT_ID, "caption": caption},
                files={"photo": (path.name, fh, "image/png")},
                timeout=30,
            )
        if r.json().get("ok"):
            return True
        log(f"telegram photo 失敗：{r.text[:200]}")
    except Exception as exc:
        log(f"telegram photo 例外：{exc!r}")
    log("telegram photo 失敗，退回純文字")
    return telegram(caption)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False))


def load_saved_session() -> str | None:
    try:
        value = SESSION_FILE.read_text().strip()
        return value or None
    except FileNotFoundError:
        return None


def save_saved_session(value: str) -> None:
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.write_text(value)
    os.chmod(SESSION_FILE, 0o600)


def load_firefox_cookies(patterns: tuple[str, ...]) -> list[dict] | None:
    """從 Firefox 各 profile 的 cookies.sqlite 讀符合 host LIKE pattern 的 cookies。"""
    with tempfile.TemporaryDirectory() as tmp:
        for prof in sorted(FIREFOX_PROFILES.glob("*")):
            if not (prof / "cookies.sqlite").is_file():
                continue
            work = Path(tmp) / prof.name
            work.mkdir()
            try:
                for name in ("cookies.sqlite", "cookies.sqlite-wal", "cookies.sqlite-shm"):
                    src = prof / name
                    if src.exists():
                        shutil.copy2(src, work / name)
                conn = sqlite3.connect(work / "cookies.sqlite")
                try:
                    where = " or ".join("host like ?" for _ in patterns)
                    rows = conn.execute(
                        "select name, value, host, path, expiry, isSecure, isHttpOnly "
                        f"from moz_cookies where ({where}) and value != ''",
                        patterns,
                    ).fetchall()
                finally:
                    conn.close()
            except sqlite3.Error:
                continue
            if rows:
                return [
                    {
                        "name": n,
                        "value": v,
                        "host": h,
                        "path": p,
                        "expiry": e,
                        "secure": bool(s),
                        "httpOnly": bool(ho),
                    }
                    for n, v, h, p, e, s, ho in rows
                ]
    return None


def fetch_status(cookie: str) -> dict:
    req = urllib.request.Request(
        STATUS_URL,
        headers={
            "Cookie": cookie,
            "Accept": "application/json",
            "x-org-id": ORG_ID,
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read())


def pct_of(meter: dict) -> float:
    limit = int(meter["limitMicroCents"])
    return int(meter["usedMicroCents"]) / limit * 100 if limit else 0.0


def usd(micro_cents: str | int) -> float:
    """micro-cent → 美元（console 前端也是除以 1e8）。"""
    return int(micro_cents) / 1e8


def fmt_reset(iso: str) -> str:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    return dt.strftime("%Y-%m-%d %H:%M")


def build_alert(status: dict, threshold: int) -> str:
    meters = status["access"]["meters"]
    month = meters["month"]
    pct = pct_of(month)
    head = "🔴" if pct >= 100 else "⚠️"
    tail = "（本期額度用完）" if pct >= 100 else f"（已過 {threshold}% 門檻）"
    return (
        f"{head} OpenCode Go 月用量已達 {pct:.1f}%{tail}\n"
        f"已用 ${usd(month['usedMicroCents']):,.2f} / ${usd(month['limitMicroCents']):,.2f}\n"
        f"5 小時窗 {pct_of(meters['fiveHour']):.1f}%｜本週 {pct_of(meters['week']):.1f}%\n"
        f"本期至 {fmt_reset(month['resetsAt'])} 重置\n"
        f"{CONSOLE_URL}"
    )


def build_test_message(status: dict) -> str:
    meters = status["access"]["meters"]
    month = meters["month"]
    return (
        "🧪 OpenCode Go 用量監測已啟用\n"
        f"月用量 {pct_of(month):.1f}%（${usd(month['usedMicroCents']):,.2f} / "
        f"${usd(month['limitMicroCents']):,.2f}）\n"
        f"5 小時窗 {pct_of(meters['fiveHour']):.1f}%｜本週 {pct_of(meters['week']):.1f}%\n"
        f"本期至 {fmt_reset(month['resetsAt'])} 重置\n"
        "超過 50% 會推播提醒（75/90/100% 也各推一次）"
    )


def note_auth_failure() -> None:
    state = load_state()
    now = time.time()
    if now - state.get("auth_alert_at", 0) < AUTH_ALERT_COOLDOWN:
        log("session 失效（24h 內已提醒過）")
        return
    msg = (
        "🔑 OpenCode Go 用量監測拿不到數字：console session 過期，瀏覽器截圖備援也失敗\n"
        "請在 Firefox 重新登入 https://opencode.ai/console"
    )
    if telegram(msg):
        state["auth_alert_at"] = now
        save_state(state)
        log("session 失效，已推播提醒")
    else:
        log("session 失效，提醒推播失敗")


def fetch_via_browser() -> tuple[dict, str | None] | None:
    """session 過期時的備援：Playwright 開 console Go 頁（必要時走 Google 登入），
    截圖並從頁面內 fetch 用量 JSON。回傳 (status, 新的 console session cookie)。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("browser fallback：沒有 playwright")
        return None
    cookies = load_firefox_cookies(("%opencode.ai%", "%google%"))
    if not cookies:
        log("browser fallback：讀不到 Firefox cookies")
        return None
    pw_cookies = [
        {
            "name": c["name"],
            "value": c["value"],
            "domain": c["host"],
            "path": c["path"],
            "expires": c["expiry"] / 1000 if c["expiry"] else -1,
            "secure": c["secure"],
            "httpOnly": c["httpOnly"],
        }
        for c in cookies
    ]
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(
                    locale="en-US", viewport={"width": 1280, "height": 900}
                )
                ctx.add_cookies(pw_cookies)
                page = ctx.new_page()
                page.goto(CONSOLE_URL, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                if "/login" in page.url:
                    page.get_by_text("Continue with Google").click(timeout=20000)
                    acct = page.get_by_text(GOOGLE_ACCOUNT).first
                    acct.wait_for(timeout=20000)
                    acct.click(timeout=10000)
                    page.wait_for_url(
                        lambda url: "/console/login" not in url and "opencode.ai" in url,
                        timeout=45000,
                    )
                    page.wait_for_timeout(2000)
                page.get_by_text("Monthly").first.wait_for(timeout=20000)
                page_text = page.inner_text("body")
                m = re.search(r"Monthly\s+(\d+)%\s+used", page_text)
                res = page.evaluate(
                    """async (org) => {
                        const r = await fetch('/console/api/go/status', {
                            headers: {'x-org-id': org, 'accept': 'application/json'}
                        });
                        return {status: r.status, text: await r.text()};
                    }""",
                    ORG_ID,
                )
                FALLBACK_SHOT.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(FALLBACK_SHOT), full_page=True)
                session_cookie = next(
                    (
                        ck["value"]
                        for ck in ctx.cookies("https://opencode.ai")
                        if ck["name"] == COOKIE_NAME
                    ),
                    None,
                )
            finally:
                browser.close()
    except Exception as exc:
        log(f"browser fallback 失敗：{exc!r}")
        return None
    if res.get("status") != 200:
        log(f"browser fallback：頁面內 API HTTP {res.get('status')}")
        return None
    status = json.loads(res["text"])
    pct = pct_of(status["access"]["meters"]["month"])
    page_pct = f"{m.group(1)}%" if m else "?"
    log(
        f"browser fallback 成功：頁面 Monthly {page_pct} used／API {pct:.1f}%"
        f"（截圖 {FALLBACK_SHOT.name}）"
    )
    return status, session_cookie


@dataclass
class Resolved:
    status: dict | None = None
    via_browser: bool = False
    session_cookie: str | None = None
    auth_failed: bool = False


def resolve_status() -> Resolved:
    """依序試：Firefox console cookie → 備援存下的 session cookie → 瀏覽器截圖備援。"""
    cookies = load_firefox_cookies(("%opencode.ai%",))
    candidates: list[str] = []
    fx_session = None
    if cookies:
        fx_session = next((c["value"] for c in cookies if c["name"] == COOKIE_NAME), None)
        if fx_session:
            candidates.append("; ".join(f"{c['name']}={c['value']}" for c in cookies))
    saved = load_saved_session()
    if saved and saved != fx_session:
        candidates.append(f"{COOKIE_NAME}={saved}")

    for i, header in enumerate(candidates):
        try:
            return Resolved(status=fetch_status(header))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                log(f"console API HTTP {exc.code}（cookie {i + 1}/{len(candidates)}）")
                continue
            log(f"status HTTP {exc.code}")
            print(f"HTTP {exc.code}")
            return Resolved()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log(f"status fetch 失敗：{exc!r}")
            print("fetch failed")
            return Resolved()

    log("console session 失效或不存在 → 改走瀏覽器截圖備援")
    fallback = fetch_via_browser()
    if fallback is None:
        return Resolved(auth_failed=True)
    status, session_cookie = fallback
    return Resolved(status=status, via_browser=True, session_cookie=session_cookie)


def check(dry: bool) -> int:
    state = load_state()
    res = resolve_status()
    if res.status is None:
        if res.auth_failed and not dry:
            note_auth_failure()
        print("no status")
        return 1

    status = res.status
    meters = status["access"]["meters"]
    month = meters["month"]
    pct = pct_of(month)
    summary = (
        f"month {pct:.2f}% (${usd(month['usedMicroCents']):.2f}/"
        f"${usd(month['limitMicroCents']):.2f}) "
        f"5h {pct_of(meters['fiveHour']):.1f}% week {pct_of(meters['week']):.1f}% "
        f"resets {month['resetsAt']}"
    )
    if res.via_browser:
        summary += " [via browser fallback]"
    print(summary)
    if dry:
        return 0
    if res.via_browser and res.session_cookie:
        save_saved_session(res.session_cookie)

    if state.get("period") != month["resetsAt"]:
        state = {"period": month["resetsAt"], "notified": []}
    notified = set(state.get("notified", []))
    crossed = [t for t in THRESHOLDS if pct >= t and t not in notified]
    if crossed:
        text = build_alert(status, crossed[-1])
        ok = telegram_photo(FALLBACK_SHOT, text) if res.via_browser else telegram(text)
        if ok:
            notified.update(crossed)
            log(f"已推播 月用量 {pct:.1f}% 門檻 {crossed}")
        else:
            log(f"推播失敗 月用量 {pct:.1f}% 門檻 {crossed}")
    state["notified"] = sorted(notified)
    state["last_check"] = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    state["last_pct"] = round(pct, 2)
    save_state(state)
    log(f"check {summary}")
    return 0


def main() -> int:
    if "--test" in sys.argv:
        res = resolve_status()
        if res.status is None:
            print("no status")
            return 1
        ok = telegram(build_test_message(res.status))
        print("test sent" if ok else "test failed")
        return 0 if ok else 1
    return check("--dry-run" in sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
