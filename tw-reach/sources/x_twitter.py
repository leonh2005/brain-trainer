"""X/Twitter 搜尋（twscrape + 本機 Firefox 登入態）。"""

import asyncio
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from twscrape import API, gather

FF_PROFILE = (
    Path.home() / "Library/Application Support/Firefox/Profiles/ro7nczf2.default-release"
)
DB_PATH = Path.home() / "CCProject/tw-reach/twscrape.db"
ACCOUNT = "steven"


def load_cookies() -> dict[str, str]:
    """從 Firefox cookie 庫複製一份讀出 x.com 的登入 cookie（避開執行中鎖定）。"""
    tmp = Path(tempfile.mkdtemp(prefix="ffcookies-"))
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(FF_PROFILE / "cookies.sqlite") + suffix)
        if src.exists():
            shutil.copy(src, tmp / f"cookies.sqlite{suffix}")
    db = sqlite3.connect(tmp / "cookies.sqlite")
    try:
        rows = db.execute(
            "SELECT name, value FROM moz_cookies "
            "WHERE host='.x.com' AND name IN ('auth_token','ct0')"
        ).fetchall()
    finally:
        db.close()
    cookies = dict(rows)
    if not cookies.get("auth_token") or not cookies.get("ct0"):
        raise RuntimeError("Firefox 裡找不到 x.com 登入態，請先在 Firefox 登入 X")
    return cookies


async def _ensure_account(api: API) -> None:
    account = await api.pool.get_account(ACCOUNT)
    if not account:
        await api.pool.add_account_cookies(ACCOUNT, json.dumps(load_cookies()))


async def _search(query: str, limit: int) -> list[dict]:
    api = API(str(DB_PATH))
    await _ensure_account(api)
    tweets = await gather(api.search(query, limit=limit))
    return [
        {
            "title": (t.rawContent or "")[:200],
            "url": t.url,
            "author": t.user.username if t.user else "",
            "date": t.date.isoformat() if t.date else "",
            "likes": t.likeCount,
        }
        for t in tweets
    ]


def search(query: str, limit: int = 20) -> list[dict]:
    return asyncio.run(_search(query, limit))
