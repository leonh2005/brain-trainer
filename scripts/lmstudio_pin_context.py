#!/usr/bin/env python3
"""把 DeepSeek 9B 固定在 context 8192。

Bionic 沒有暴露 Context Length 設定，所以用 LaunchAgent 每 5 分鐘檢查：
- 模型沒載入 → 用 8192 載入
- 模型載入了但 context 不是 8192，且目前閒置 → 重新載入
不會在模型推論中（status != idle）打斷它。
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

HOME = Path.home()
LMS = HOME / ".lmstudio/bin/lms"
MODEL = "deepseek-v4-pro-qwen3.5-9b-uncensored-heretic-i1"
CTX = 16384
TTL = "86400"
LOG = HOME / "CCProject/logs/lmstudio_pin_context.log"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=180)


def status() -> list[dict] | None:
    r = run([str(LMS), "ps", "--json"])
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout or "[]")
    except json.JSONDecodeError:
        return None


def load() -> None:
    log("載入模型 context=8192")
    r = run([str(LMS), "load", MODEL, "-c", str(CTX), "--gpu", "max", "--ttl", TTL])
    log(f"load rc={r.returncode} {r.stdout[-200:] if r.stdout else ''}")


def main() -> int:
    models = status()
    if models is None:
        return 0  # 核心還沒起來（Bionic 沒開），下次再說
    me = next((m for m in models if m.get("modelKey") == MODEL), None)
    if me is None:
        load()
        return 0
    if me.get("contextLength") == CTX:
        return 0
    if me.get("status") != "idle":
        log(f"context={me.get('contextLength')}，但正在推論，先不重載")
        return 0
    log(f"context={me.get('contextLength')} != {CTX}，重載")
    run([str(LMS), "unload", "--all"])
    time.sleep(1)
    load()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
