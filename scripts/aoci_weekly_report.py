#!/usr/bin/env python3
"""AOCI 試點一週成效報告：索引是否對齊、有沒有過期、大小變化，推 Telegram。"""
from __future__ import annotations

import json
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
REPO = HOME / "CCProject"
AOCI = HOME / ".local/bin/aoci"
TOKEN_FILE = HOME / "CCProject/.secrets/telegram_token.txt"
CHAT_ID = "7556217543"
LOG = HOME / "CCProject/logs/aoci_weekly_report.log"


def sh(args: list[str]) -> str:
    try:
        return subprocess.run(args, cwd=REPO, capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return ""


def telegram(text: str) -> bool:
    token = TOKEN_FILE.read_text().strip()
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as exc:
        with open(LOG, "a") as fh:
            fh.write(f"[{datetime.now()}] telegram 失敗 {exc!r}\n")
        return False


def main() -> int:
    status = {}
    try:
        status = json.loads(sh([str(AOCI), "status", "--json"]) or "{}")
    except json.JSONDecodeError:
        pass
    gov = status.get("governance", {})
    entries = status.get("index_entries", 0)
    code_file = REPO / "aoci.code.txt"
    size_kb = code_file.stat().st_size / 1024 if code_file.exists() else 0
    tokens = int(code_file.stat().st_size / 3) if code_file.exists() else 0
    maintains = sh(["git", "log", "--oneline", "--", "aoci.code.txt"]).strip()
    maintain_count = len([l for l in maintains.splitlines() if l])

    if gov.get("aligned"):
        state = "✅ 已對齊"
        advice = "索引跟得上程式碼，暫時不需要維護。"
    elif gov.get("stale") or gov.get("missing"):
        state = "⚠️ 需要維護"
        advice = f"缺 {gov.get('missing', 0)} 條、過期 {gov.get('stale', 0)} 條：改完程式碼後要叫 agent 跑 aoci_maintain。"
    else:
        state = f"⚠️ {gov.get('result', '未知')}"
        advice = "跑 aoci verify 看詳細原因。"

    msg = (
        f"🗺️ AOCI 一週成效報告（command-center）\n"
        f"{datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
        f"索引：{entries} 條｜{tokens:,} tokens｜{size_kb:.1f} KB\n"
        f"狀態：{state}\n"
        f"缺漏：{gov.get('missing', 0)}／過期：{gov.get('stale', 0)}／孤兒：{gov.get('orphan', 0)}\n"
        f"索引異動次數：{maintain_count}\n\n"
        f"{advice}\n\n"
        f"請決定：保留、擴大範圍，或撤掉。"
    )
    ok = telegram(msg)
    with open(LOG, "a") as fh:
        fh.write(f"[{datetime.now()}] {'sent' if ok else 'failed'} entries={entries} aligned={gov.get('aligned')}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
