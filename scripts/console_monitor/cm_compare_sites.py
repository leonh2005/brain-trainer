# -*- coding: utf-8 -*-
"""三個比價網作為蝦皮的間接來源。

蝦皮的搜尋 API 有 JS 簽名 header + 滑動驗證（2026-11-29 實測），
但飛比 / BigGo / Yahoo 拍賣都已經把蝦皮商品索引好了，且完全不用登入。

實測穩定度（2026-11-29，各 3 輪）：飛比 200/580KB/0.3s、BigGo 200/480KB/0.7s、
Yahoo 200/500KB/0.3s，全部 3/3 成功、無封鎖。

限制：比價網索引有延遲（幾小時～一天），但二手主機不是秒殺品，可接受。
"""
from __future__ import annotations

import hashlib
import re
import time
from typing import Any
from urllib.parse import quote, unquote

import requests
from bs4 import BeautifulSoup
from cm_config import CONSOLES
from cm_sources import matches_console

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}
TIMEOUT = 25
ACCESSORY_WORDS = ("散熱", "防塵", "收納", "手把", "搖桿", "搖竿", "手掣", "控制器", "擴充卡",
                   "方向盤", "賽車", "貼膜", "保護貼", "殼", "套", "包", "座", "線", "卡",
                   "電池", "充電", "中控", "StrikePack", "GameSir", "良值", "八位堂",
                   "遙控", "遊戲片", "沉默之丘", "惡靈古堡", "方向盤", "耳機", "鍵盤",
                   "TCA", "CAPTAIN", "機師", "AIRBUS", "THRUSTMASTER", "圖馬斯特", "飛行",
                   "模擬器", "方向盤", "踏板", "格鬥", "街機", "大搖")


def _uid(source: str, title: str) -> str:
    return f"{source}|{hashlib.md5(title.encode()).hexdigest()[:12]}"


def _price(text: str) -> int | None:
    m = re.search(r"(\d[\d,]{2,7})", text)
    return int(m.group(1).replace(",", "")) if m else None


def _is_accessory(title: str) -> bool:
    return any(w in title for w in ACCESSORY_WORDS)


def _reject(title: str, key: str) -> bool:
    """太短、配件、或不符合主機 require/forbid 規則就丟。"""
    return len(title) < 10 or _is_accessory(title) or not matches_console(title, key)


def _item(source: str, platform: str, title: str, price: int,
          key: str, url: str) -> dict[str, Any]:
    return {
        "uid": _uid(source, title),
        "source": source,
        "platform": platform,
        "console": key,
        "name": title[:120],
        "price": price,
        "seller": platform,
        "posted_ts": int(time.time()),
        "url": url,
        "hints": "",
    }


def fetch_feebee(key: str) -> list[dict[str, Any]]:
    """飛比：卡片含 a[title] 完整標題 + 文字裡的價格與平台。"""
    url = f"https://feebee.com.tw/s/{quote(CONSOLES[key]['ruten_query'])}/"
    try:
        html = requests.get(url, headers=HEADERS, timeout=TIMEOUT).text
    except Exception:
        return []
    soup = BeautifulSoup(html, "html.parser")
    minimum = CONSOLES[key].get("price_min", 1000)
    out = []
    for card in soup.select(".js-item-container")[:40]:
        a = card.select_one("a[title]")
        if not a:
            continue
        title = (a.get("title") or "").strip()
        if _reject(title, key):
            continue
        text = card.get_text(" ", strip=True)
        price = _price(text.replace(title, "", 1))
        if price is None or price < minimum:
            continue
        platform = next((p for p in ("蝦皮", "露天", "momo", "PChome", "酷澎", "Yahoo")
                         if p in text), "")
        href = (a.get("href") or "").strip()
        item_url = href if href.startswith("http") else f"https://feebee.com.tw{href}"
        out.append(_item("feebee", platform, title, price, key, item_url or url))
    return out


def _biggo_link(card) -> str:
    """BigGo 走 /r/?purl=<encoded> 導購，purl 解碼後才是真實商品網址。"""
    for a in card.select("a[href]"):
        m = re.search(r"[?&]purl=([^&]+)", a.get("href", ""))
        if m:
            return unquote(m.group(1))
    return ""


def fetch_biggo(key: str) -> list[dict[str, Any]]:
    """BigGo：商品圖 alt 是標題，價格在 product-price 元素。"""
    query = CONSOLES[key].get("biggo_query", CONSOLES[key]["ruten_query"])
    url = f"https://biggo.com.tw/s/{quote(query)}/"
    try:
        html = requests.get(url, headers=HEADERS, timeout=TIMEOUT).text
    except Exception:
        return []
    soup = BeautifulSoup(html, "html.parser")
    minimum = CONSOLES[key].get("price_min", 1000)
    out = []
    cards = soup.select('[class*="product-item-list-PC"]') or soup.select('[class*="product-item"]')
    for card in cards[:30]:
        img = card.select_one("img[alt]")
        if not img:
            continue
        title = (img.get("alt") or "").strip()
        # 第一層 img 常是廣告標籤，不是商品
        if title in ("type tag", "") or _reject(title, key):
            continue
        price_el = card.select_one('[class*="product-price"]')
        price = _price(price_el.get_text(" ", strip=True)) if price_el else _price(title)
        if price is None or price < minimum:
            continue
        out.append(_item("biggo", "", title, price, key, _biggo_link(card) or url))
    return out


def fetch_yahoo(key: str) -> list[dict[str, Any]]:
    """Yahoo 拍賣：img alt 含「直購價」才是商品卡，parent a 的 href 是商品頁。"""
    url = f"https://tw.bid.yahoo.com/search/auction/product?p={quote(CONSOLES[key]['ruten_query'])}"
    try:
        html = requests.get(url, headers=HEADERS, timeout=TIMEOUT).text
    except Exception:
        return []
    soup = BeautifulSoup(html, "html.parser")
    minimum = CONSOLES[key].get("price_min", 1000)
    out = []
    for img in soup.select("img[alt]"):
        title = (img.get("alt") or "").strip()
        m = re.search(r"直購價\s*(\d[\d,]{2,7})", title)
        if not m:
            continue
        if _reject(title, key):
            continue
        price = int(m.group(1).replace(",", ""))
        if price < minimum:
            continue
        a = img.find_parent("a")
        href = (a.get("href") or "").strip() if a else ""
        if href.startswith("/"):
            href = f"https://tw.bid.yahoo.com{href}"
        out.append(_item("yahoo", "Yahoo拍賣", title, price, key, href or url))
        if len(out) >= 40:
            break
    return out


FETCHERS = {
    "feebee": fetch_feebee,
    "biggo": fetch_biggo,
    "yahoo": fetch_yahoo,
}


def fetch_compare_sites(key: str) -> list[dict[str, Any]]:
    """三家一起抓，單一失敗不影響其他。"""
    out = []
    for fn in FETCHERS.values():
        try:
            out.extend(fn(key))
        except Exception:
            continue
        time.sleep(0.5)
    return out
