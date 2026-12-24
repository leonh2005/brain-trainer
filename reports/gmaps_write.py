#!/usr/bin/env python3
"""把已分類的地點寫進 Google Maps 的 食/衣/住/行/育/樂 清單（人類速度、可續跑）。

安全設計：
* 只「加入」，不「移除」：點之前先讀該清單列的 aria-checked，
  已勾選（true）就跳過，避免把原本就存好的地點取消。
* 每一筆之間隨機 4–10 秒；每 12 筆插入 45–90 秒長休息。
* 連續 4 筆失敗就中止（避免被判定異常後繼續硬跑）。
* 進度寫在 out/gmaps_write_state.json，重跑會跳過已完成的。

用法：
  python3 gmaps_write.py --limit 3 --delay-max 2      # 小量測試
  python3 gmaps_write.py                              # 正式（深夜跑）
"""
import argparse
import json
import pathlib
import random
import re
import sys
import time
import urllib.parse

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
PROFILE = str(pathlib.Path.home() / ".local/share/colab-profile")
CLASSIFIED = HERE / "out" / "gmaps_saved_classified.json"
STATE = HERE / "out" / "gmaps_write_state.json"
CATS = ["食", "衣", "住", "行", "育", "樂"]


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"done": {}, "failed": {}, "created": []}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def find_row(pg, name, retry=True):
    """在「儲存至清單中」面板找指定清單列，回傳 (locator, checked) 或 (None, None)。"""
    rows = pg.locator('div[role="menuitemradio"]')
    for i in range(rows.count()):
        r = rows.nth(i)
        try:
            lines = [l.strip() for l in r.inner_text().split("\n") if l.strip()]
        except Exception:
            continue
        # 第一行是圖示字符，清單名稱在後面幾行
        if name in lines:
            return r, r.get_attribute("aria-checked") == "true"
    if retry:
        # 面板可能還沒載入新清單：關掉再開一次
        try:
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(600)
            pg.locator('button[aria-label*="儲存"]').first.click()
            pg.wait_for_timeout(2200)
        except Exception:
            pass
        return find_row(pg, name, retry=False)
    return None, None


def ensure_list(pg, name):
    """在已儲存頁面建立清單（若已存在就不做）。"""
    pg.goto("https://www.google.com/maps/", timeout=90000, wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)
    pg.get_by_text("已儲存", exact=True).first.click()
    pg.wait_for_timeout(3000)
    body = pg.locator("div[role='main']").first.inner_text()
    if re.search(rf"^{re.escape(name)}$", body, re.M):
        log(f"清單「{name}」已存在")
        return True
    try:
        pg.get_by_role("button", name=re.compile("新增清單")).first.click(timeout=8000)
        pg.wait_for_timeout(1500)
        inp = pg.locator('input[type="text"]').last
        inp.fill(name)
        pg.wait_for_timeout(500)
        pg.get_by_role("button", name=re.compile("建立|儲存|Create")).last.click(timeout=8000)
        pg.wait_for_timeout(2500)
        log(f"已建立清單「{name}」")
        return True
    except Exception as e:
        log(f"建立「{name}」失敗：{str(e)[:80]}")
        return False


def add_place(pg, place, cat):
    q = urllib.parse.quote(place)
    pg.goto(f"https://www.google.com/maps/search/{q}", timeout=90000, wait_until="domcontentloaded")
    pg.wait_for_timeout(3500)

    btn = pg.locator('button[aria-label*="儲存"]').first
    if not btn.count():
        # 可能是「多筆結果」列表頁：點第一個地點進去
        try:
            link = pg.locator('a[href*="/maps/place/"]').first
            if link.count():
                link.click(timeout=8000)
                pg.wait_for_timeout(3000)
                btn = pg.locator('button[aria-label*="儲存"]').first
        except Exception:
            pass
    if not btn.count():
        return "no-save-button"
    aria = btn.get_attribute("aria-label") or ""
    if f"「{cat}」" in aria:
        return "already"

    btn.click()
    pg.wait_for_timeout(2000)
    row, checked = find_row(pg, cat)
    if row is None:
        pg.keyboard.press("Escape")
        return "list-not-found"
    if checked:
        pg.keyboard.press("Escape")
        return "already"

    row.click()
    pg.wait_for_timeout(1500)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(800)
    return "saved"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay-min", type=float, default=4.0)
    ap.add_argument("--delay-max", type=float, default=10.0)
    ap.add_argument("--cats", default=",".join(CATS))
    args = ap.parse_args()

    data = json.loads(CLASSIFIED.read_text(encoding="utf-8"))
    cats = [c for c in args.cats.split(",") if c]
    todo = [(c, r["name"]) for c in cats for r in data["buckets"].get(c, [])]
    log(f"待處理 {len(todo)} 筆（類別：{cats}）")

    st = load_state()
    if args.limit:
        todo = todo[: args.limit]

    fail_streak = 0
    n = 0
    with sync_playwright() as p:
        ctx = p.firefox.launch_persistent_context(
            PROFILE, headless=False, timeout=60000, viewport={"width": 1400, "height": 950})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        for c in cats:
            ensure_list(pg, c)

        for cat, name in todo:
            if name in st["done"].get(cat, []):
                continue
            try:
                res = add_place(pg, name, cat)
            except Exception as e:
                res = f"err: {str(e)[:60]}"

            if res == "saved":
                st["done"].setdefault(cat, []).append(name)
                fail_streak = 0
                log(f"✓ [{cat}] {name}")
            elif res in ("already",):
                st["done"].setdefault(cat, []).append(name)
                fail_streak = 0
                log(f"= [{cat}] {name}（已存在）")
            else:
                st["failed"].setdefault(cat, []).append({"name": name, "why": res})
                fail_streak += 1
                log(f"✗ [{cat}] {name} → {res}")
                if fail_streak >= 4:
                    log("連續失敗 4 次，中止（避免被判定異常）")
                    save_state(st)
                    break

            save_state(st)
            n += 1
            if n % 12 == 0:
                pause = random.uniform(45, 90)
                log(f"長休息 {pause:.0f}s")
                time.sleep(pause)
            else:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

        ctx.close()

    total = sum(len(v) for v in st["done"].values())
    log(f"=== 結束：本次處理 {n}，累計完成 {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
