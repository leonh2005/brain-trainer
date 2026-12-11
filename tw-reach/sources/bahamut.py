"""巴哈姆特搜尋（Playwright，搜尋頁為 JS 渲染）。"""

import urllib.parse

from playwright.sync_api import sync_playwright


def search(query: str, limit: int = 20) -> list[dict]:
    url = f"https://search.gamer.com.tw/?q={urllib.parse.quote(query)}"
    results: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_context().new_page()
        try:
            page.goto(url, timeout=30000)
            page.wait_for_timeout(3500)
            seen: set[str] = set()
            for it in page.query_selector_all("a[href*='C.php']"):
                href = it.get_attribute("href") or ""
                text = (it.inner_text() or "").strip().replace("\n", " ")
                if not href or not text or href in seen:
                    continue
                seen.add(href)
                results.append({"title": text[:80], "url": href})
                if len(results) >= limit:
                    break
        finally:
            browser.close()
    return results
