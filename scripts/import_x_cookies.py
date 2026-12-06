"""把 Firefox 的 X/Twitter 登入態用 CDP 注入 Agent-Reach 專用 Chrome profile。

流程：讀 Firefox cookies 副本 → 停 agent-reach 瀏覽器 → 帶 debug port 啟動 Chrome
→ Network.setCookie 注入 → 關閉（Chrome 落盤）。
"""
import asyncio
import json
import sqlite3
import subprocess
import time
import urllib.request

FF_DB = "/Users/steven/CCProject/.tmp_ffcookies/cookies.sqlite"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = "/Users/steven/.agent-reach/browser/profile"
PORT = 9222


def http_json(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    return json.loads(urllib.request.urlopen(req, timeout=5).read())


def load_cookies():
    db = sqlite3.connect(FF_DB)
    rows = db.execute(
        """SELECT host, name, value, path, expiry, isSecure, isHttpOnly, sameSite
           FROM moz_cookies
           WHERE host LIKE '%x.com%' OR host LIKE '%twitter.com%'"""
    ).fetchall()
    db.close()
    return rows


async def inject(cookies, ws_url):
    import websockets

    async with websockets.connect(ws_url, max_size=None) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Network.enable"}))
        await ws.recv()
        i, ok, fail = 2, 0, 0
        for host, name, value, path, expiry, secure, httponly, samesite in cookies:
            params = {
                "name": name,
                "value": value,
                "domain": host,
                "path": path or "/",
                "secure": bool(secure),
                "httpOnly": bool(httponly),
            }
            if expiry:
                params["expires"] = float(expiry)
            ss = {0: "None", 1: "Lax", 2: "Strict"}.get(samesite)
            if ss:
                params["sameSite"] = ss
            await ws.send(
                json.dumps({"id": i, "method": "Network.setCookie", "params": params})
            )
            resp = json.loads(await ws.recv())
            if resp.get("result", {}).get("success"):
                ok += 1
            else:
                fail += 1
                print(f"  失敗: {name} -> {resp.get('error') or resp.get('result')}")
            i += 1
        print(f"注入結果: {ok} 成功 / {fail} 失敗")
        return ok


def main():
    cookies = load_cookies()
    print(f"Firefox 讀到 {len(cookies)} 個 X 相關 cookie")
    if not any(c[1] == "auth_token" for c in cookies):
        print("錯誤: 沒有 auth_token，Firefox 可能未登入")
        return

    print("停止 agent-reach 專用瀏覽器…")
    subprocess.run(["agent-reach", "browser", "stop"], capture_output=True)
    time.sleep(2)

    print("啟動暫存 Chrome（帶 debug port）…")
    proc = subprocess.Popen(
        [
            CHROME,
            f"--user-data-dir={PROFILE}",
            "--headless=new",
            f"--remote-debugging-port={PORT}",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for _ in range(30):
            try:
                http_json(f"http://127.0.0.1:{PORT}/json/version")
                break
            except Exception:
                time.sleep(0.5)
        else:
            print("Chrome debug port 沒起來")
            return

        target = http_json(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
        asyncio.run(inject(cookies, target["webSocketDebuggerUrl"]))
    finally:
        print("關閉暫存 Chrome（讓 cookie 落盤）…")
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        time.sleep(1)


if __name__ == "__main__":
    main()
