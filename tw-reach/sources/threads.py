"""Threads 搜尋（Playwright + Firefox 登入態）。"""

import shutil
import sqlite3
import tempfile
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

FF_PROFILE = (
    Path.home() / "Library/Application Support/Firefox/Profiles/ro7nczf2.default-release"
)


def load_cookies() -> dict[str, str]:
    tmp = Path(tempfile.mkdtemp(prefix="ffthreads-"))
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(FF_PROFILE / "cookies.sqlite") + suffix)
        if src.exists():
            shutil.copy(src, tmp / f"cookies.sqlite{suffix}")
    db = sqlite3.connect(tmp / "cookies.sqlite")
    try:
        rows = db.execute(
            "SELECT name, value FROM moz_cookies WHERE host LIKE '%threads%'"
        ).fetchall()
    finally:
        db.close()
    return dict(rows)


def search(query: str, limit: int = 20) -> list[dict]:
    cookies = load_cookies()
    if not cookies:
        raise RuntimeError("Firefox 裡沒有 threads 登入態")
    results: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context()
        ctx.add_cookies(
            [
                {"name": k, "value": v, "domain": ".threads.com", "path": "/"}
                for k, v in cookies.items()
            ]
        )
        page = ctx.new_page()
        try:
            page.goto(
                "https://www.threads.com/search?q=" + urllib.parse.quote(query),
                timeout=30000,
            )
            page.wait_for_timeout(5000)
            for item in page.query_selector_all("div[data-pressable-container]"):
                link = item.query_selector("a[href*='/post/']")
                text = (item.inner_text() or "").strip().replace("\n", " ")
                if not text:
                    continue
                href = link.get_attribute("href") if link else ""
                if href.startswith("/"):
                    href = "https://www.threads.com" + href
                results.append({"title": text[:160], "url": href})
                if len(results) >= limit:
                    break
        finally:
            browser.close()
    return results
