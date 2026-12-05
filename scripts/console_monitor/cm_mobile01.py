# -*- coding: utf-8 -*-
"""Mobile01 小惡魔市集：本機 IP 被 Akamai 擋（403），改經 r.jina.ai 代理抓取。

只做「關鍵字搜尋頁」解析；Mobile01 不提供刊登日期，posted_ts 一律視為當下，
去重靠商品 id，所以同一件不會重複通知。
"""
from __future__ import annotations

import re
import time
from typing import Any

import requests

from cm_config import CONSOLES
from cm_sources import apply_excludes, matches_console

PROXY = "https://r.jina.ai/"
BASE = "https://www.mobile01.com/marketsearch.php"
TIMEOUT = 40

# [![Image 3: 標題](圖) 標題 0人詢問中 21,280元](https://www.mobile01.com/marketcommodity.php?id=2331378)
CARD_RE = re.compile(
    r"\[!\[Image \d+: [^\]]*\]\([^)]*\)\s*(?P<title>[^\]]+?)\s+\d+人詢問中\s+"
    r"(?P<price>[\d,]+)元\]\((?P<url>https://www\.mobile01\.com/marketcommodity\.php\?id=(?P<id>\d+))\)"
)


def parse_mobile01(markdown: str, now_ts: int, key: str) -> list[dict[str, Any]]:
    """純函式：把 markdown 轉成 items，方便離線測試。"""
    minimum = CONSOLES[key]["price_min"]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in CARD_RE.finditer(markdown):
        title = re.sub(r"\s+", " ", match.group("title")).strip()
        if len(title) < 6 or match.group("id") in seen:
            continue
        if not matches_console(title, key) or not apply_excludes(title, key):
            continue
        price = int(match.group("price").replace(",", ""))
        if price < minimum:
            continue
        seen.add(match.group("id"))
        out.append({
            "uid": f"mobile01|{key}|{match.group('id')}",
            "source": "mobile01",
            "console": key,
            "name": title[:120],
            "price": price,
            "seller": "mobile01",
            "posted_ts": now_ts,
            "url": match.group("url"),
            "hints": "",
        })
    return out


def fetch_mobile01(key: str) -> list[dict[str, Any]]:
    query = CONSOLES[key].get("mobile01_query") or CONSOLES[key]["ruten_query"]
    url = f"{PROXY}{BASE}?k={requests.utils.quote(query)}&c=23"
    try:
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=TIMEOUT)
        resp.raise_for_status()
    except Exception:
        return []
    return parse_mobile01(resp.text, int(time.time()), key)
