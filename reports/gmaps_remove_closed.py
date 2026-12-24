#!/usr/bin/env python3
"""把 Google Maps 上「永久停業」的已儲存地點，從所有清單移除。

安全設計（重要）：
* 開啟地點頁後**先確認頁面出現「永久關閉／永久停業」字樣**，沒看到就跳過 ——
  避免誤刪「暫時關閉」或正常營業的地點。
* 只點 aria-checked="true" 的清單列（等於取消儲存），不碰未勾選的。
* 人類速度：每筆 4–10 秒，每 10 筆休息 45–90 秒。
* 連續失敗 4 次中止。
* 每筆結果寫進 out/gmaps_remove_log.jsonl。

用法：
  python3 gmaps_remove_closed.py --dry-run     # 只列出將要刪除的
  python3 gmaps_remove_closed.py               # 實際執行
"""
import argparse
import json
import pathlib
import random
import re
import time
import urllib.parse

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
PROFILE = str(pathlib.Path.home() / ".local/share/colab-profile")
SRC = HERE / "out" / "gmaps_saved.json"
LOG = HERE / "out" / "gmaps_remove_log.jsonl"

CLOSED_PAT = re.compile(r"永久關閉|永久停業|已永久歇業|Permanently closed")


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def collect_closed():
    """讀 gmaps_closed_found.jsonl 裡「已確認永久停業」的地點。"""
    src = HERE / "out" / "gmaps_closed_found.jsonl"
    found = {}
    if not src.exists():
        return []
    for line in src.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("permanently_closed"):
            found[r["name"]] = {"name": r["name"], "lists": r.get("lists", [])}
    return list(found.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--delay-min", type=float, default=4.0)
    ap.add_argument("--delay-max", type=float, default=10.0)
    args = ap.parse_args()

    closed = collect_closed()
    log(f"清單中標示永久停業：{len(closed)} 筆")
    for c in closed:
        log(f"  - {c['name']}（{len(c['lists'])} 個清單）")
    if args.dry_run or not closed:
        return 0

    done, fail_streak = 0, 0
    with sync_playwright() as p:
        ctx = p.firefox.launch_persistent_context(
            PROFILE, headless=False, timeout=60000, viewport={"width": 1400, "height": 950})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        for item in closed:
            name = item["name"]
            try:
                pg.goto(f"https://www.google.com/maps/search/{urllib.parse.quote(name)}",
                        timeout=90000, wait_until="domcontentloaded")
                pg.wait_for_timeout(3500)
                page_text = pg.inner_text("body")
                if not CLOSED_PAT.search(page_text):
                    log(f"skip {name}（頁面沒有永久停業字樣，可能是暫時關閉）")
                    continue

                btn = pg.locator('button[aria-label*="儲存"]').first
                if not btn.count():
                    log(f"skip {name}（找不到儲存按鈕）")
                    continue
                btn.click()
                pg.wait_for_timeout(2000)

                rows = pg.locator('div[role="menuitemradio"]')
                removed = []
                for i in range(rows.count()):
                    r = rows.nth(i)
                    if r.get_attribute("aria-checked") == "true":
                        label = (r.inner_text() or "").split("\n")
                        label = [x for x in label if x.strip() and len(x.strip()) > 1]
                        r.click()
                        removed.append(label[0] if label else "?")
                        time.sleep(random.uniform(1.2, 2.4))
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(600)

                line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "name": name,
                        "removed_from": removed}
                LOG.parent.mkdir(parents=True, exist_ok=True)
                with LOG.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(line, ensure_ascii=False) + "\n")
                log(f"✓ 移除 {name}（{len(removed)} 個清單：{', '.join(removed[:3])}）")
                done += 1
                fail_streak = 0
            except Exception as e:
                fail_streak += 1
                log(f"✗ {name}：{str(e)[:80]}")
                if fail_streak >= 4:
                    log("連續失敗 4 次，中止")
                    break

            if done and done % 10 == 0:
                pause = random.uniform(45, 90)
                log(f"長休息 {pause:.0f}s")
                time.sleep(pause)
            else:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

        ctx.close()

    log(f"=== 結束：移除 {done} 筆")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
