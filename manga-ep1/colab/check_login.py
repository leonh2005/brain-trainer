#!/usr/bin/env python3
"""驗證 Colab 登入 profile 是否可用（只讀，不改任何東西）。

用法：~/.venvs/studio/bin/python colab/check_login.py
"""
import sys
from pathlib import Path

PROFILE = Path.home() / ".local/share/colab-profile"

def main() -> int:
    if not PROFILE.exists() or not any(PROFILE.iterdir()):
        print("✗ profile 不存在或是空的：", PROFILE)
        print("  先跑 colab/login.sh 並手動登入 Google")
        return 1

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("✗ playwright 未安裝（要用 ~/.venvs/studio/bin/python）")
        return 1

    with sync_playwright() as p:
        try:
            ctx = p.firefox.launch_persistent_context(
                str(PROFILE), headless=True, timeout=60000)
        except Exception as e:
            print("✗ Playwright 開不起這個 profile：", str(e)[:200])
            print("  可能原因：profile 版本與 Playwright Firefox 不相容，或 profile 被佔用")
            return 1
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://colab.research.google.com/", timeout=45000,
                      wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            content = page.content()
            title = page.title()
            signed_in = ("Sign in" not in content and "登入" not in content) or \
                        ("accounts.google.com" not in page.url and "drive" in content.lower())
            print("頁面標題：", title[:80])
            print("目前 URL：", page.url[:100])
            if signed_in:
                print("✓ 已登入（profile 可用）")
                return 0
            print("△ 可能未登入——請重跑 colab/login.sh 確認 Google 登入")
            return 2
        finally:
            ctx.close()

if __name__ == "__main__":
    raise SystemExit(main())
