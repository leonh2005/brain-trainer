#!/usr/bin/env python3
"""把台彩「上看頭獎」資料從 Mac 取回，快取到 Oracle VM。

原因：api.taiwanlottery.com 封鎖 Oracle 雲端 IP（VM 直接打永遠 403），
Mac 的 IP 沒被擋，所以由 Mac 抓、SSH 推給 VM，VM 的 lottery_monitor.py 讀快取。

用法：python3 scripts/lottery_cache_sync.py
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

API_URL = "https://api.taiwanlottery.com/TLCAPIWeB/Lottery/uptoPrize"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120",
    "Accept": "application/json, */*",
    "Referer": "https://www.taiwanlottery.com/",
    "Origin": "https://www.taiwanlottery.com",
}
SSH_KEY = os.path.expanduser("~/.ssh/oracle_line_bot")
VM = "ubuntu@161.33.6.190"
CACHE_PATH = "~/telebot/cache/uptoPrize.json"
LOG = os.path.expanduser("~/CCProject/logs/lottery_cache_sync.log")


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    Path(LOG).parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a") as fh:
        fh.write(f"[{stamp}] {msg}\n")


def main():
    import urllib.request

    try:
        req = urllib.request.Request(API_URL, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
        data = json.loads(raw)
        items = data.get("content", {}).get("uptoPrizeList", [])
        if not items:
            log(f"API 回應沒有 uptoPrizeList，放棄（{len(raw)} bytes）")
            return 1
    except Exception as exc:
        log(f"取資料失敗：{exc!r}")
        return 1

    cmd = [
        "ssh", "-i", SSH_KEY, "-p", "4546",
        "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", VM,
        f"mkdir -p ~/telebot/cache && cat > {CACHE_PATH}",
    ]
    result = subprocess.run(cmd, input=raw, capture_output=True, timeout=60)
    if result.returncode != 0:
        log(f"推送失敗：{result.stderr.decode()[:200]}")
        return 1
    log(f"OK 推送 {len(raw)} bytes，{len(items)} 筆")
    return 0


if __name__ == "__main__":
    sys.exit(main())
