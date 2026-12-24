#!/usr/bin/env python3
"""Colab 上跑 H3 6 秒生成：上傳 notebook → Run all → 輪詢到完成 → 抓影片。

用法：~/.venvs/studio/bin/python colab/colab_h3_run.py
背景執行，最多等 45 分鐘。
"""
import sys
import time
from pathlib import Path

PROFILE = Path.home() / ".local/share/colab-profile"
NOTEBOOK = Path(__file__).resolve().parent / "h3_6s.ipynb"
SHOT = Path("/tmp/colab_shots")
SHOT.mkdir(exist_ok=True)

from playwright.sync_api import sync_playwright


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

with sync_playwright() as p:
    ctx = p.firefox.launch_persistent_context(
        str(PROFILE), headless=True, timeout=60000,
        viewport={"width": 1400, "height": 900},
        accept_downloads=True)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        log("1) 開 Colab 首頁")
        page.goto("https://colab.research.google.com/", timeout=60000,
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)

        log("2) Upload h3_6s.ipynb")
        page.click('text=Upload notebook', timeout=20000)
        page.wait_for_timeout(1500)
        page.set_input_files('input[type=file]', str(NOTEBOOK), timeout=20000)
        page.wait_for_url("**/drive/**", timeout=90000)
        page.wait_for_timeout(8000)
        log(f"   notebook: {page.url[:90]}")

        log("3) Ctrl+F9 Run all")
        page.keyboard.press("Control+F9")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(SHOT / "h3_01_started.png"))

        # 輪詢：每 60 秒檢查輸出，最多 45 分鐘
        deadline = time.time() + 45 * 60
        last_seen = ""
        i = 0
        while time.time() < deadline:
            page.wait_for_timeout(60000)
            i += 1
            try:
                outs = page.locator('.output_subarea, .output').all_inner_texts()
                text = "\n".join(outs)
            except Exception:
                text = ""
            tail = text[-300:].replace("\n", " | ")
            if tail != last_seen:
                log(f"   [{i}m] {tail[:250]}")
                last_seen = tail
            else:
                log(f"   [{i}m] (無變化)")
            page.screenshot(path=str(SHOT / f"h3_poll_{i:02d}.png"))

            if "done " in text and "min)" in text:
                log("4) 生成完成")
                break
            if "Error" in tail or "Traceback" in tail:
                log("✗ 偵測到錯誤")
                break

        # 抓完整輸出
        outs = page.locator('.output_subarea, .output').all_inner_texts()
        print("=== 全部輸出 ===", flush=True)
        for o in outs:
            print(o[:1500].replace('\n', ' | '), flush=True)
            print('---', flush=True)
        page.screenshot(path=str(SHOT / "h3_final.png"))

        # 嘗試下載影片（最後一個 cell 執行後會觸發 files.download）
        log("5) 嘗試抓下載")
        try:
            dl = page.wait_for_event("download", timeout=60000)
            out = Path("/tmp/h3_6s.mp4")
            dl.save_as(str(out))
            log(f"   下載完成: {out} ({out.stat().st_size/1e6:.1f} MB)")
        except Exception as e:
            log(f"   沒有下載事件（{str(e)[:80]}）——影片可能在 Colab 上，需手動抓")
    except Exception as e:
        log(f"✗ 錯誤: {str(e)[:250]}")
        try:
            page.screenshot(path=str(SHOT / "h3_error.png"))
        except Exception:
            pass
    finally:
        ctx.close()
