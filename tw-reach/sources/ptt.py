"""PTT 板內搜尋（免登入，網頁版）。"""

import urllib.parse
import urllib.request

from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)


def fetch(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Cookie": "over18=1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def search(board: str, query: str, limit: int = 20) -> list[dict]:
    """搜尋指定看板內的文章。"""
    url = f"https://www.ptt.cc/bbs/{board}/search?q={urllib.parse.quote(query)}"
    html = fetch(url)
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict] = []
    for ent in soup.select("div.r-ent"):
        a = ent.select_one("div.title a")
        if not a:
            continue  # 已刪除的文章沒有 a
        nrec = ent.select_one("div.nrec span")
        author = ent.select_one("div.author")
        date = ent.select_one("div.date")
        results.append(
            {
                "title": a.get_text(strip=True),
                "url": "https://www.ptt.cc" + a["href"],
                "pushes": nrec.get_text(strip=True) if nrec else "",
                "author": author.get_text(strip=True) if author else "",
                "date": date.get_text(strip=True) if date else "",
            }
        )
        if len(results) >= limit:
            break
    return results


def read(url: str) -> dict:
    """讀取單篇文章內容。"""
    html = fetch(url)
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("#main-content .article-metaline-right + .article-metaline")
    main = soup.select_one("#main-content")
    body = ""
    if main:
        # 移除 meta 與推文，只留正文
        for tag in main.select(".article-metaline, .article-metaline-right, .push, .f2"):
            tag.decompose()
        body = main.get_text("\n", strip=True)
    return {
        "title": title.get_text(strip=True) if title else "",
        "url": url,
        "body": body[:8000],
    }
