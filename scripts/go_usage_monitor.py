#!/usr/bin/env python3
"""每日監測 OpenCode Go 用量；monthly 用量達 50% 時自動切換至 DeepSeek V4.1 Flash。

資料來源：https://opencode.ai/inference/go/v1/usage
規則：
- 只讀取 ~/.claude/settings.json 的 Go key，絕不把 key 寫入 log 或輸出。
- monthly.percent >= 50 時，將 CC 與 OpenCode 的預設模型改為 deepseek-v4.1-flash。
- 每個月只切換一次（以 monthly.resetsAt 為狀態鍵，idempotent）。
- 不切換正在運行的 CC session，避免干擾對話；只改新 session 的預設值。
- log：~/CCProject/logs/go-usage-monitor.log
- state：~/CCProject/logs/go-usage-monitor-state.json
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
CC_SETTINGS = HOME / ".claude/settings.json"
OC_SETTINGS = HOME / ".config/opencode/opencode.json"
LOG = HOME / "CCProject/logs/go-usage-monitor.log"
STATE = HOME / "CCProject/logs/go-usage-monitor-state.json"
USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
THRESHOLD = 50
TARGET_CC_MODEL = "deepseek-v4.1-flash"
TARGET_OC_MODEL = "opencode-go/deepseek-v4.1-flash"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    print(msg)


def go_key() -> str:
    if os.environ.get("OPENCODE_GO_API_KEY"):
        return os.environ["OPENCODE_GO_API_KEY"]
    d = json.loads(CC_SETTINGS.read_text(encoding="utf-8"))
    env = d.get("env", {})
    return env.get("ANTHROPIC_API_KEY") or env.get("ANTHROPIC_AUTH_TOKEN") or ""


def fetch_usage(key: str) -> dict:
    req = urllib.request.Request(
        USAGE_URL,
        headers={"Authorization": "Bearer " + key, "user-agent": "claude-cli/2.1.337 (external, cli)"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def switch_models() -> None:
    # Claude Code: 只改 ANTHROPIC_MODEL，保留其他 env 與設定
    d = json.loads(CC_SETTINGS.read_text(encoding="utf-8"))
    old = d.get("env", {}).get("ANTHROPIC_MODEL")
    d.setdefault("env", {})["ANTHROPIC_MODEL"] = TARGET_CC_MODEL
    CC_SETTINGS.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # OpenCode: 只加/改頂層 model
    o = json.loads(OC_SETTINGS.read_text(encoding="utf-8"))
    o["model"] = TARGET_OC_MODEL
    OC_SETTINGS.write_text(json.dumps(o, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"[switch] CC ANTHROPIC_MODEL {old} -> {TARGET_CC_MODEL}; OpenCode model -> {TARGET_OC_MODEL}")


def main() -> int:
    try:
        key = go_key()
        if not key:
            log("[error] 找不到 Go API key，未切換")
            return 1
        usage = fetch_usage(key)["usage"]
        rolling = usage.get("rolling", {})
        weekly = usage.get("weekly", {})
        monthly = usage.get("monthly", {})
        pct = monthly.get("percent", 0)
        log(
            f"[usage] rolling={rolling.get('percent')}%({rolling.get('status')}) "
            f"weekly={weekly.get('percent')}%({weekly.get('status')}) "
            f"monthly={pct}%({monthly.get('status')}) "
            f"monthly_resets={monthly.get('resetsAt')}"
        )

        month_key = str(monthly.get("resetsAt", "unknown"))
        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        if state.get("switched_for") == month_key:
            log("[skip] 本月份已切換過")
            return 0
        if pct < THRESHOLD:
            log(f"[skip] monthly {pct}% < {THRESHOLD}%，維持現有模型")
            return 0

        switch_models()
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"switched_for": month_key, "at": datetime.now().isoformat(timespec="seconds")},
                                    ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log(f"[done] monthly 達 {pct}% (>= {THRESHOLD}%)，已切換至 DeepSeek V4.1 Flash")
        return 0
    except urllib.error.HTTPError as e:
        log(f"[error] usage API HTTP {e.code}")
        return 1
    except Exception as e:
        log(f"[error] {type(e).__name__}: {str(e)[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
