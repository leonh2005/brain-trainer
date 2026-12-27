#!/usr/bin/env python3
"""OpenCode Go 方案月用量監測：月用量達 50% 推 Telegram（75/90/100% 也各推一次）。

資料來源：opencode.ai console 的 `/console/api/go/status` → `access.meters.month`
（需要 Firefox 已登入 console 的 __Host-console_session cookie；每次直接讀
Firefox cookies.sqlite，所以只要 Firefox 保持登入就能跑）。
排程：LaunchAgent com.steven.opencode-go-usage，每 30 分鐘執行一次。

用法：
  python3 scripts/opencode_go_usage.py            # 正常檢查（必要時推播 + 寫狀態）
  python3 scripts/opencode_go_usage.py --dry-run  # 只印結果，不推播、不寫狀態
  python3 scripts/opencode_go_usage.py --test     # 推一則目前用量到 Telegram 驗證
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
ORG_ID = "org_01M5MRDFPY7HHHW6DH7EDG817E"
STATUS_URL = "https://opencode.ai/console/api/go/status"
CONSOLE_URL = f"https://opencode.ai/console/{ORG_ID}/go"
FIREFOX_PROFILES = HOME / "Library/Application Support/Firefox/Profiles"
COOKIE_NAME = "__Host-console_session"
STATE = HOME / ".local/share/opencode_go_usage_state.json"
TOKEN_FILE = HOME / "CCProject/.secrets/telegram_token.txt"
CHAT_ID = "7556217543"
LOG = HOME / "CCProject/logs/opencode_go_usage.log"
TZ = ZoneInfo("Asia/Taipei")
THRESHOLDS = (50, 75, 90, 100)  # 月用量百分比門檻，每期各推一次
AUTH_ALERT_COOLDOWN = 24 * 3600  # console session 失效提醒最多一天一次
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


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False))


def load_cookie_header() -> str | None:
    """從 Firefox 各 profile 的 cookies.sqlite 拼出 opencode.ai 的 Cookie header。"""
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
                    rows = conn.execute(
                        "select name, value from moz_cookies "
                        "where host like '%opencode.ai%' and value != ''"
                    ).fetchall()
                finally:
                    conn.close()
            except sqlite3.Error:
                continue
            if any(name == COOKIE_NAME for name, _ in rows):
                return "; ".join(f"{name}={value}" for name, value in rows)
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
        log("console session 失效（24h 內已提醒過）")
        return
    msg = (
        "🔑 OpenCode Go 用量監測讀不到 console（session 過期或未登入）\n"
        "請在 Firefox 重新登入 https://opencode.ai/console 就會恢復。"
    )
    if telegram(msg):
        state["auth_alert_at"] = now
        save_state(state)
        log("console session 失效，已推播提醒")
    else:
        log("console session 失效，提醒推播失敗")


def check(dry: bool) -> int:
    cookie = load_cookie_header()
    if not cookie:
        log("找不到 opencode.ai 的 Firefox console session cookie")
        print("no cookie")
        return 1
    try:
        status = fetch_status(cookie)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            print(f"auth failed HTTP {exc.code}")
            if not dry:
                note_auth_failure()
        else:
            log(f"status HTTP {exc.code}")
            print(f"HTTP {exc.code}")
        return 1
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log(f"status fetch 失敗：{exc!r}")
        print("fetch failed")
        return 1

    meters = status["access"]["meters"]
    month = meters["month"]
    pct = pct_of(month)
    summary = (
        f"month {pct:.2f}% (${usd(month['usedMicroCents']):.2f}/"
        f"${usd(month['limitMicroCents']):.2f}) "
        f"5h {pct_of(meters['fiveHour']):.1f}% week {pct_of(meters['week']):.1f}% "
        f"resets {month['resetsAt']}"
    )
    print(summary)
    if dry:
        return 0

    state = load_state()
    if state.get("period") != month["resetsAt"]:
        state = {"period": month["resetsAt"], "notified": []}
    notified = set(state.get("notified", []))
    crossed = [t for t in THRESHOLDS if pct >= t and t not in notified]
    if crossed:
        if telegram(build_alert(status, crossed[-1])):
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
        cookie = load_cookie_header()
        if not cookie:
            print("no cookie")
            return 1
        status = fetch_status(cookie)
        ok = telegram(build_test_message(status))
        print("test sent" if ok else "test failed")
        return 0 if ok else 1
    return check("--dry-run" in sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
