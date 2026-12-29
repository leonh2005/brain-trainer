"""OpenCode Go（opencode.ai）共用設定：給直接呼叫 LLM API 的小腳本使用。

CCProject 裡原本直連 api.deepseek.com 的程式，統一改走 OpenCode Go 的
OpenAI-compatible 端點，固定用 deepseek-v4.1-flash（與整體 Claude Code 後端一致）。
金鑰來源（依序）：OPENCODE_API_KEY / OPENCODE_GO_API_KEY 環境變數 →
~/.claude/settings.json 的 env.ANTHROPIC_AUTH_TOKEN → .secrets/opencode_go_api_key.txt。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

OPENCODE_GO_BASE_URL = "https://opencode.ai/zen/go/v1"
OPENCODE_GO_MODEL = "deepseek-v4.1-flash"

# console Go 用量 API（給監測腳本等用）
OPENCODE_CONSOLE_ORG = "org_01M5MRDFPY7HHHW6DH7EDG817E"
OPENCODE_GO_STATUS_URL = "https://opencode.ai/console/api/go/status"

SECRETS_DIR = Path(__file__).resolve().parent.parent / ".secrets"

# opencode go 的 OpenAI-compatible 端點要求帶 x-opencode-session（否則 400）。
# 用穩定值即可；不同用途可傳不同 seed。
_DEFAULT_SESSION = hashlib.sha256(b"ccproject-opencode-go").hexdigest()


def session_id(seed: str = "") -> str:
    if not seed:
        return _DEFAULT_SESSION
    return hashlib.sha256(seed.encode()).hexdigest()


def default_headers(seed: str = "") -> dict[str, str]:
    return {"x-opencode-session": session_id(seed)}


def api_key() -> str | None:
    """回傳 OpenCode Go API key；找不到回 None（不丟例外，讓呼叫端決定怎麼降級）。"""
    for name in ("OPENCODE_API_KEY", "OPENCODE_GO_API_KEY"):
        v = os.environ.get(name, "").strip()
        if v:
            return v
    settings = Path.home() / ".claude" / "settings.json"
    try:
        env = json.loads(settings.read_text()).get("env", {})
        for name in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
            v = str(env.get(name, "")).strip()
            if v:
                return v
    except Exception:
        pass
    try:
        v = (SECRETS_DIR / "opencode_go_api_key.txt").read_text().strip()
        if v:
            return v
    except OSError:
        pass
    return None
