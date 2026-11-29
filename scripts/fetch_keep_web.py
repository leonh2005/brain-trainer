# -*- coding: utf-8 -*-
"""Google Keep → Obsidian 00_收件匣/keep 自動同步。

Keep 沒有公開 API，用 Playwright + Firefox 已登入的 cookies 開 keep.google.com 抓筆記。
每篇用「內容 hash」當檔名，已存在就跳過（天然去重）。

排程：每天一次（見 com.steven.keep-sync LaunchAgent）
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

VAULT = (Path.home() / 'Library' / 'CloudStorage'
         / 'GoogleDrive-leonh2005@gmail.com' / '我的雲端硬碟'
         / '📚 學習 & 筆記' / '第二大腦')
OUT_DIR = VAULT / '00_收件匣' / 'keep'
FF_PROFILE = Path.home() / 'Library/Application Support/Firefox/Profiles/ro7nczf2.default-release'
STATE = Path.home() / 'CCProject/keep_sync_state.json'
NOTE_SELECTOR = 'div[class*="IZ65Hb-n0tgWb"]'
UI_NOISE = ('輸入記事內容', 'Take a note')


def load_cookies():
    src = FF_PROFILE / 'cookies.sqlite'
    tmp = '/tmp/keep_ffck.sqlite'
    shutil.copy2(src, tmp)
    conn = sqlite3.connect(tmp)
    rows = conn.execute(
        "SELECT name, value, host, path, expiry, isSecure FROM moz_cookies "
        "WHERE host LIKE '%google.com' AND name != ''").fetchall()
    conn.close()
    os.remove(tmp)
    out = []
    for name, value, host, path, expiry, is_secure in rows:
        try:
            e = float(expiry or -1)
            if e > 1e12:
                e /= 1000
            if e <= 0:
                e = -1
        except Exception:
            e = -1
        out.append({'name': name, 'value': value, 'domain': host,
                    'path': path or '/', 'expires': e, 'httpOnly': False,
                    'secure': bool(is_secure), 'sameSite': 'Lax'})
    return out


def fetch_notes():
    cookies = load_cookies()
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=True)
        ctx = browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:137.0) Gecko/20100101 Firefox/137.0')
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.goto('https://keep.google.com/', timeout=45000, wait_until='domcontentloaded')
        page.wait_for_timeout(6000)

        if 'accounts.google.com' in page.url:
            browser.close()
            raise RuntimeError('Google 登入失效，請在 Firefox 重新登入')

        # 滾動累積（虛擬滾動會回收畫面上的卡片）
        seen = {}
        idle = 0
        for _ in range(15):
            batch = page.evaluate(f"""() => {{
                const cards = document.querySelectorAll('{NOTE_SELECTOR}');
                return Array.from(cards).map(c => (c.innerText || '').trim());
            }}""")
            before = len(seen)
            for t in batch:
                if t and len(t) > 20:
                    seen[hashlib.md5(t.encode()).hexdigest()] = t
            idle = idle + 1 if len(seen) == before else 0
            if idle >= 3:
                break
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(1200)

        browser.close()
    return seen


def slug(text):
    first = text.strip().splitlines()[0][:40]
    s = re.sub(r'[\\/:*?"<>|#\n]', '-', first).strip(' -')
    return s or 'untitled'


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        notes = fetch_notes()
    except Exception as e:
        print(f'抓取失敗: {type(e).__name__}: {e}')
        return 1

    notes = {h: t for h, t in notes.items()
             if not any(x in t[:30] for x in UI_NOISE)}
    print(f'抓到 {len(notes)} 篇筆記')

    written = 0
    today = time.strftime('%Y-%m-%d')
    for h, text in notes.items():
        path = OUT_DIR / f'{slug(text)}-{h[:6]}.md'
        if any(OUT_DIR.glob(f'*-{h[:6]}.md')):
            continue
        content = f"""---
source: google-keep
captured_at: {today}
keep_hash: {h}
tags: [keep-sync]
status: inbox
---

# {slug(text)}

{text}
"""
        path.write_text(content, encoding='utf-8')
        written += 1

    print(f'新寫入 {written} 篇（已存在 {len(notes) - written} 篇）')
    json.dump({'last_run': today, 'total': len(notes)},
              open(STATE, 'w'), ensure_ascii=False)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
