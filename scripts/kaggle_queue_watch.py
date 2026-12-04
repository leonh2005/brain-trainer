#!/usr/bin/env python3
"""監看 Kaggle kernel 狀態，狀態改變時推 Telegram。

用法：python3 scripts/kaggle_queue_watch.py
設定檔：~/.local/share/kaggle_watch.json  {"kernels": ["user/slug", ...]}
狀態：~/.local/share/kaggle_watch_state.json
"""
import json
import os
import subprocess
import time
from pathlib import Path

HOME = Path.home()
KAGGLE = str(HOME / ".local/bin/kaggle")
CONFIG = HOME / ".local/share/kaggle_watch.json"
STATE = HOME / ".local/share/kaggle_watch_state.json"
TOKEN = (HOME / "CCProject/.secrets/telegram_token.txt").read_text().strip()
CHAT = "7556217543"
LOG = HOME / "CCProject/logs/kaggle_watch.log"


def log(msg):
    with open(LOG, "a") as fh:
        fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def telegram(msg):
    subprocess.run(
        ["curl", "-s", "-X", "POST",
         f"https://api.telegram.org/bot{TOKEN}/sendMessage",
         "-d", f"chat_id={CHAT}", "--data-urlencode", f"text={msg}"],
        capture_output=True, timeout=20,
    )


def status(ref):
    try:
        out = subprocess.run([KAGGLE, "kernels", "status", ref],
                             capture_output=True, text=True, timeout=60).stdout
        for word in ("QUEUED", "RUNNING", "COMPLETE", "ERROR", "CANCEL"):
            if word in out:
                return word
    except Exception as exc:
        log(f"status {ref} failed: {exc!r}")
    return None


def main():
    kernels = json.loads(CONFIG.read_text()).get("kernels", [])
    try:
        state = json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    changed = False
    for ref in kernels:
        current = status(ref)
        if not current:
            continue
        previous = state.get(ref)
        if current != previous:
            log(f"{ref}: {previous} -> {current}")
            if current in ("RUNNING", "COMPLETE", "ERROR"):
                icon = {"RUNNING": "🟢", "COMPLETE": "✅", "ERROR": "❌"}[current]
                telegram(f"{icon} Kaggle {ref}\n狀態：{current}")
            state[ref] = current
            changed = True

    if changed:
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
