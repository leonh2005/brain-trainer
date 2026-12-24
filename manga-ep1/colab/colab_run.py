#!/usr/bin/env python3
"""Colab 自動化：上傳 notebook → 選 GPU → 執行 cell → 抓輸出。

用法：
  ~/.venvs/studio/bin/python colab/colab_run.py --upload-and-check
  ~/.venvs/studio/bin/python colab/colab_run.py --headed   # 看得到視窗（除錯用）
"""
import argparse
import sys
from pathlib import Path

PROFILE = Path.home() / ".local/share/colab-profile"
NOTEBOOK = Path(__file__).resolve().parent / "wan_i2v_colab.ipynb"
SHOT_DIR = Path("/tmp/colab_shots")

ap = argparse.ArgumentParser()
ap.add_argument("--headed", action="store_true")
ap.add_argument("--upload-and-check", action="store_true",
                help="上傳 notebook、選 T4、跑 GPU 檢查 cell、印出結果")
args = ap.parse_args()

from playwright.sync_api import sync_playwright

SHOT_DIR.mkdir(exist_ok=True)

def shot(page, name):
    p = SHOT_DIR / f"{name}.png"
    page.screenshot(path=str(p), full_page=False)
    print(f"  [shot] {p}", flush=True)

with sync_playwright() as p:
    ctx = p.firefox.launch_persistent_context(
        str(PROFILE), headless=not args.headed, timeout=60000,
        viewport={"width": 1400, "height": 900})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        print("1) 開 Colab 首頁", flush=True)
        page.goto("https://colab.research.google.com/", timeout=60000,
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)

        print("2) 點 Upload notebook", flush=True)
        page.click('text=Upload notebook', timeout=20000)
        page.wait_for_timeout(1500)
        shot(page, "01_upload_dialog")

        print("3) 上傳本機 notebook", flush=True)
        # Colab 上傳對話框會出現 input[type=file]
        page.set_input_files('input[type=file]', str(NOTEBOOK), timeout=20000)
        page.wait_for_timeout(3000)
        shot(page, "02_after_upload")

        # 等 notebook 載入（URL 變成 /notebook/...）
        print("4) 等 notebook 載入", flush=True)
        page.wait_for_url("**/drive/**", timeout=90000)
        page.wait_for_timeout(8000)
        print("   URL:", page.url[:100])
        shot(page, "03_notebook_loaded")

        print("5) 找執行按鈕與 cell 數量", flush=True)
        code_cells = page.locator('.cell.code, .codecell').count()
        print(f"   code cells: {code_cells}")

        # Colab 的執行全部：Runtime menu → Run all
        print("6) 點 toolbar 的 Run all", flush=True)
        try:
            page.click('text=Run all', timeout=15000)
            print("   Run all clicked")
        except Exception as e:
            print("   toolbar 失敗，改按 Ctrl+F9：", str(e)[:100])
            page.keyboard.press("Control+F9")
        page.wait_for_timeout(2000)
        shot(page, "04_run_all_clicked")

        # 等第一個 cell 出結果（最多 3 分鐘：開 runtime + nvidia-smi）
        print("7) 等輸出（最多 180 秒）", flush=True)
        page.wait_for_timeout(30000)
        shot(page, "05_running_30s")
        page.wait_for_timeout(60000)
        shot(page, "06_running_90s")
        page.wait_for_timeout(300000)
        shot(page, "07_running_180s")

        # 抓輸出文字
        outs = page.locator('.output_subarea, .output').all_inner_texts()
        print("=== 輸出 ===")
        for o in outs[:5]:
            print(o[:800].replace('\n', ' | '))
    except Exception as e:
        print("✗ 錯誤：", str(e)[:300])
        shot(page, "99_error")
        raise SystemExit(1)
    finally:
        ctx.close()
