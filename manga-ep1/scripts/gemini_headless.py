#!/usr/bin/env python3
"""Gemini 網頁版「真 headless」生圖：Playwright + Firefox cookies 注入。

用法：
  python3 scripts/firefox_google_cookies.py            # 先匯出 cookies
  ~/.venvs/pw/bin/python scripts/gemini_headless.py --text "提示詞" --out out/chars/x.png

注意：免費額度約 20 張/天；Google 對自動化敏感，若出現驗證碼會回報 CAPTCHA_BLOCK。
"""
from __future__ import annotations
import argparse, asyncio, base64, json, sys, time
from pathlib import Path

from playwright.async_api import async_playwright


async def run(prompt: str, out: Path, cookies_path: Path, timeout: int, refs: list[Path] | None = None) -> int:
    refs = refs or []
    cookies = json.loads(cookies_path.read_text())
    t0 = time.time()
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True,
            args=["--disable-blink-features=AutomationControlled"])
        ctx = await b.new_context(viewport={"width": 1512, "height": 950}, locale="zh-TW")
        await ctx.add_cookies(cookies)
        page = await ctx.new_page()
        await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(6000)
        if "accounts.google.com" in page.url:
            print("NEED_LOGIN（cookie 過期，重跑 firefox_google_cookies.py）"); await b.close(); return 1
        page_txt = await page.locator("body").inner_text()
        if "登入即可儲存活動" in page_txt:
            print("NEED_LOGIN（重跑 firefox_google_cookies.py）"); await b.close(); return 1
        body = (await page.content())[:5000].lower()
        if "異常流量" in body or "unusual traffic" in body:
            print("CAPTCHA_BLOCK"); await b.close(); return 2
        if refs:
            await page.get_by_label("上傳與工具").click()
            await page.wait_for_timeout(1000)
            inp = page.locator("input[type=file]")
            n = await inp.count()
            uploaded = False
            for i in range(n):
                try:
                    await inp.nth(i).set_input_files([str(p) for p in refs])
                    uploaded = True
                    break
                except Exception:
                    continue
            if not uploaded:
                print("UPLOAD_FAIL")
                await b.close()
                return 4
            for _ in range(60):
                await page.wait_for_timeout(2000)
                if "正在上傳" not in await page.locator("body").inner_text():
                    break
            await page.wait_for_timeout(2000)
        comp = page.locator("rich-textarea [contenteditable='true'], [contenteditable='true']").first
        await comp.click()
        await page.keyboard.insert_text(prompt)
        await page.keyboard.press("Enter")
        img = page.locator("model-response").locator("img").last
        await img.wait_for(timeout=timeout * 1000, state="visible")
        await page.wait_for_timeout(1500)
        data_url = await page.evaluate("""() => {
            const imgs = document.querySelectorAll('model-response img');
            const im = imgs[imgs.length - 1];
            if (!im || !im.naturalWidth) return null;
            const c = document.createElement('canvas');
            c.width = im.naturalWidth; c.height = im.naturalHeight;
            c.getContext('2d').drawImage(im, 0, 0);
            return c.toDataURL('image/png');
        }""")
        await b.close()
        if not data_url:
            print("no image"); return 3
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data_url.split(",", 1)[1]))
        print(f"OK {out} ({out.stat().st_size//1024}KB) {time.time()-t0:.0f}s")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cookies", default="/tmp/gm_cookies.json")
    ap.add_argument("--ref", action="append", default=[], help="參考/待編修圖片路徑，可重複")
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()
    return asyncio.run(run(args.text, Path(args.out), Path(args.cookies), args.timeout,
                           [Path(r) for r in args.ref]))

if __name__ == "__main__":
    raise SystemExit(main())
