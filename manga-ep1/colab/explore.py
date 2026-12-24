#!/usr/bin/env python3
"""Colab 自動化探索：headless 開 Colab，回報登入狀態與關鍵 UI 元素。

用法：~/.venvs/studio/bin/python colab/explore.py [--headed]
"""
import argparse
import sys
from pathlib import Path

PROFILE = Path.home() / ".local/share/colab-profile"

ap = argparse.ArgumentParser()
ap.add_argument("--headed", action="store_true", help="顯示瀏覽器視窗")
args = ap.parse_args()

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    ctx = p.firefox.launch_persistent_context(
        str(PROFILE), headless=not args.headed, timeout=60000)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto("https://colab.research.google.com/", timeout=60000,
                  wait_until="domcontentloaded")
        page.wait_for_timeout(8000)   # 等 Angular 渲染

        print("URL:", page.url)
        print("title:", page.title())

        # 登入狀態
        html = page.content()
        print("signed_in_hint:", "accounts.google.com" not in page.url)

        # 找關鍵元素
        checks = {
            "welcome heading": 'text=歡迎使用 Colab',
            "file menu": '[aria-label="File"], [aria-label="檔案"]',
            "new notebook": 'text=新增筆記本',
            "upload": 'text=上傳',
            "recent tab": 'text=最近使用過的',
        }
        for name, sel in checks.items():
            try:
                n = page.locator(sel).count()
                print(f"  {name}: {n} 個")
            except Exception as e:
                print(f"  {name}: ERR {str(e)[:60]}")

        # dump 一些按鈕的 aria-label，方便後續定位
        labels = page.eval_on_selector_all(
            "button[aria-label], [role=button][aria-label]",
            "els => els.slice(0, 30).map(e => e.getAttribute('aria-label'))")
        print("aria-labels:", [x for x in labels if x][:20])

        page.screenshot(path="/tmp/colab_explore.png", full_page=False)
        print("screenshot: /tmp/colab_explore.png")
    finally:
        ctx.close()
