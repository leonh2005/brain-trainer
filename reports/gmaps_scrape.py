#!/usr/bin/env python3
"""抓 Google Maps「已儲存地點」的所有清單與地點（用已登入的 Firefox profile）。

輸出：out/gmaps_saved.json
  {"lists": [{"name": ..., "count": ..., "places": [{"name","rating","price","category","status"}]}]}
"""
import json
import pathlib
import re
import sys
import time

from playwright.sync_api import sync_playwright

PROFILE = str(pathlib.Path.home() / ".local/share/colab-profile")
OUT = pathlib.Path(__file__).resolve().parent / "out" / "gmaps_saved.json"
META = re.compile(r"^([\d.]+)\(([\d,]+)\)")


def parse_items(text):
    """把側欄文字解析成地點清單。

    實際結構（2026-12 版 Google Maps）：
        名稱
        4.5(1,234)
        $200-400        （可能沒有）
        · 餐廳           （分類，可能沒有）
        附註
    """
    SKIP = {"", "附註", "新增清單說明", "分享", "新增地點", "清單", "已標記", "地圖",
            "新增清單", "儲存", "更多"}
    places = []
    cur = None
    pending = None

    def flush():
        nonlocal cur, pending
        if cur and cur.get("name"):
            places.append(cur)
        cur = None

    for raw in text.split("\n"):
        ln = raw.strip()
        if ln in SKIP:
            continue
        m = META.match(ln)
        if m:
            cur = {"name": pending or "", "rating": m.group(1), "reviews": m.group(2),
                   "price": "", "category": "", "status": "open"}
            pending = None
            continue
        if ln.startswith("·"):
            if cur is not None:
                cur["category"] = ln.lstrip("· ").strip()
            continue
        if ln.startswith("$"):
            if cur is not None:
                cur["price"] = ln
            continue
        if ln in ("暫時關閉", "永久關閉"):
            if cur is not None:
                cur["status"] = ln
            continue
        # 其餘視為地點名稱
        flush()
        pending = ln
    flush()
    return [x for x in places if x["name"] and x["name"] not in ("Saved places",)]


def main() -> int:
    with sync_playwright() as p:
        ctx = p.firefox.launch_persistent_context(
            PROFILE, headless=True, timeout=60000, viewport={"width": 1500, "height": 1000})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto("https://www.google.com/maps/", timeout=90000, wait_until="domcontentloaded")
        pg.wait_for_timeout(8000)
        pg.get_by_text("已儲存", exact=True).first.click()
        pg.wait_for_timeout(4000)

        panel = pg.locator("div[role='main']").first
        overview = panel.inner_text() if panel.count() else pg.inner_text("body")

        # 從總覽抓「清單名 + 數量」
        lists = []
        for ln in overview.split("\n"):
            ln = ln.strip()
            m = re.match(r"^(.+?)\s*$", ln)
            if m and ("個地點" in ln or "私人" in ln):
                pass
        # 改用 regex 掃「名稱\n私人·N 個地點」
        flat = [l.strip() for l in overview.split("\n") if l.strip()]
        for i, ln in enumerate(flat):
            if "個地點" in ln and i > 0:
                name = flat[i - 1]
                cnt = re.search(r"(\d+)\s*個地點", ln)
                if name and cnt and name not in ("", "新增清單"):
                    lists.append({"name": name, "count": int(cnt.group(1))})

        # 去重（同名同數量只留一次）
        seen, uniq = set(), []
        for l in lists:
            k = (l["name"], l["count"])
            if k not in seen:
                seen.add(k)
                uniq.append(l)
        lists = uniq
        print(f"找到 {len(lists)} 個清單", flush=True)
        for l in lists:
            print(f"  {l['name']} ({l['count']})", flush=True)

        result = {"fetched_at": time.strftime("%Y-%m-%d %H:%M"), "lists": []}
        OUT.parent.mkdir(parents=True, exist_ok=True)

        for l in lists:
            name = l["name"]
            try:
                pg.get_by_text(name, exact=True).first.click(timeout=8000)
            except Exception as e:
                print(f"[{name}] 點不到：{str(e)[:60]}", flush=True)
                continue
            pg.wait_for_timeout(2500)
            last, stable = 0, 0
            for _ in range(40):
                txt = panel.inner_text()
                items = parse_items(txt)
                if len(items) == last:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                    last = len(items)
                pg.evaluate("""() => {
                    const el = document.querySelector("div[role='main'] [role='feed'], div[role='main'] .m6QErb");
                    const target = el || document.querySelector("div[role='main']");
                    if (target) target.scrollTop = target.scrollHeight;
                }""")
                pg.wait_for_timeout(1200)
            places = parse_items(panel.inner_text())
            print(f"[{name}] {len(places)} 個地點（清單標示 {l['count']}）", flush=True)
            result["lists"].append({"name": name, "count": l["count"], "places": places})
            OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

            # 回上一層
            try:
                pg.go_back()
                pg.wait_for_timeout(1500)
            except Exception:
                pass

        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        total = sum(len(l["places"]) for l in result["lists"])
        print(f"=== 完成：{len(result['lists'])} 個清單、{total} 個地點 → {OUT}", flush=True)
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
