#!/usr/bin/env python3
"""從 Firefox 匯出 Google/Gemini 登入用 cookies（給 gemini_headless.py 用）。

用法：python3 scripts/firefox_google_cookies.py [--profile 名稱片段] [--out /tmp/gm_cookies.json]
注意：輸出含登入憑證，僅存本機暫存（chmod 600），勿進版控。
"""
from __future__ import annotations
import argparse, json, os, shutil, sqlite3, tempfile, time
from pathlib import Path

PROFILES = Path.home() / "Library/Application Support/Firefox/Profiles"

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="default-release")
    ap.add_argument("--out", default="/tmp/gm_cookies.json")
    args = ap.parse_args()
    prof_dir = next((p for p in PROFILES.iterdir() if args.profile in p.name and p.is_dir()), None)
    if not prof_dir:
        print("找不到 profile:", args.profile); return 1
    tmp = Path(tempfile.mkdtemp(prefix="ffck"))
    for name in ("cookies.sqlite", "cookies.sqlite-wal"):
        src = prof_dir / name
        if src.exists():
            shutil.copy(src, tmp / name)
    con = sqlite3.connect(f"file:{tmp/'cookies.sqlite'}?mode=ro", uri=True)
    rows = con.execute("select name,value,host,path,expiry,isSecure,isHttpOnly,sameSite "
                       "from moz_cookies where host like '%google%'").fetchall()
    ss_map = {-1: "Lax", 0: "None", 1: "Lax", 2: "Strict"}
    now, cookies = time.time(), []
    for name, value, host, path, expiry, sec, http, ss in rows:
        exp = -1
        if expiry and int(expiry) > 0:
            e = int(expiry)
            exp = e // 1000 if e > 10**12 else e
            if exp < now:
                continue
        same = ss_map.get(int(ss) if ss is not None else -1, "Lax")
        if same == "None" and not sec:
            same = "Lax"
        cookies.append({"name": name, "value": value, "domain": host, "path": path or "/",
                        "expires": exp, "secure": bool(sec), "httpOnly": bool(http), "sameSite": same})
    out = Path(args.out)
    out.write_text(json.dumps(cookies, ensure_ascii=False))
    os.chmod(out, 0o600)
    print(f"{len(cookies)} cookies → {out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
