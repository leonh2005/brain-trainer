#!/usr/bin/env python3
"""檢查已儲存的每個地點是否「永久停業」（逐一開地點頁確認）。

只讀，不改任何東西。結果寫入 out/gmaps_closed_found.jsonl（可續跑）。

用法：python3 gmaps_closed_check.py [--limit N] [--delay 2.5]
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
OUT = HERE / "out" / "gmaps_closed_found.jsonl"

CLOSED = re.compile(r"永久關閉|永久停業|已永久歇業|Permanently closed")
TEMP = re.compile(r"暫時關閉|暫時停業|Temporarily closed")


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_unique():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    seen = {}
    for lst in data["lists"]:
        for p in lst["places"]:
            seen.setdefault(p["name"], set()).add(lst["name"])
    return [(n, sorted(ls)) for n, ls in seen.items()]


def load_done():
    done = set()
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            try:
                done.add(json.loads(line)["name"])
            except Exception:
                continue
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=2.5)
    args = ap.parse_args()

    places = load_unique()
    done = load_done()
    todo = [(n, ls) for n, ls in places if n not in done]
    if args.limit:
        todo = todo[: args.limit]
    log(f"總地點 {len(places)}，已檢查 {len(done)}，本次 {len(todo)}")

    closed_n = temp_n = 0
    with sync_playwright() as p:
        ctx = p.firefox.launch_persistent_context(
            PROFILE, headless=True, timeout=60000, viewport={"width": 1300, "height": 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        for i, (name, lists) in enumerate(todo, 1):
            try:
                pg.goto(f"https://www.google.com/maps/search/{urllib.parse.quote(name)}",
                        timeout=90000, wait_until="domcontentloaded")
                pg.wait_for_timeout(1800)
                text = pg.inner_text("body")
                rec = {"name": name, "lists": lists, "permanently_closed": bool(CLOSED.search(text)),
                       "temporarily_closed": bool(TEMP.search(text)),
                       "checked_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            except Exception as e:
                rec = {"name": name, "lists": lists, "error": str(e)[:120],
                       "checked_at": time.strftime("%Y-%m-%d %H:%M:%S")}

            with OUT.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

            if rec.get("permanently_closed"):
                closed_n += 1
                log(f"[{i}/{len(todo)}] 永久停業：{name}")
            elif rec.get("temporarily_closed"):
                temp_n += 1
                log(f"[{i}/{len(todo)}] 暫時停業：{name}")
            elif i % 25 == 0:
                log(f"[{i}/{len(todo)}] …（永久 {closed_n}／暫時 {temp_n}）")

            time.sleep(random.uniform(args.delay * 0.7, args.delay * 1.4))

        ctx.close()

    log(f"=== 結束：永久停業 {closed_n}、暫時停業 {temp_n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
