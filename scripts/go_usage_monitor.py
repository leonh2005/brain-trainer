#!/usr/bin/env python3
"""Monitor OpenCode Go 用量並管理所有 harness 的預設模型。

規則（Steven 2026-12-28 指定）：
- 預設（monthly < 50%）：Kimi K3.1 Pro（kimi-k3.1-pro）
- monthly >= 50%：DeepSeek V4.1 Flash（deepseek-v4.1-flash）
- monthly 重置後自動回到 Kimi K3.1 Pro
- 用 /v1/usage 的 monthly.percent 與 monthly.resetsAt 判斷，每 15 分鐘檢查一次
- 不改正在運作的互動 session，只改預設值；不呼叫模型（零額度）

管理對象：
- Claude Code: ~/.claude/settings.json 的 env.ANTHROPIC_MODEL 與頂層 model
- OpenCode: ~/.config/opencode/opencode.json 的 model（opencode-go/<id>）
- Codex (CCR): ~/.codex/config.toml 的 model／CCR configured model，
  並確保 ~/.codex/ccr-model-catalog.json 有 opencode/<id> 條目

log：~/CCProject/logs/go-usage-monitor.log
state：~/CCProject/logs/go-usage-monitor-state.json
"""
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
CC_SETTINGS = HOME / ".claude/settings.json"
OC_SETTINGS = HOME / ".config/opencode/opencode.json"
CODEX_CONFIG = HOME / ".codex/config.toml"
CODEX_CATALOG = HOME / ".codex/ccr-model-catalog.json"
LOG = HOME / "CCProject/logs/go-usage-monitor.log"
STATE = HOME / "CCProject/logs/go-usage-monitor-state.json"
BACKUP_DIR = HOME / "claude-config-backups/go-model-policy"
USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
THRESHOLD = 50
DEFAULT_MODEL = "kimi-k3.1-pro"
HEAVY_MODEL = "deepseek-v4.1-flash"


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


def backup_configs(tag: str) -> None:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    dst = BACKUP_DIR / f"{stamp}-{tag}"
    dst.mkdir(parents=True, exist_ok=True)
    for src in (CC_SETTINGS, OC_SETTINGS, CODEX_CONFIG, CODEX_CATALOG):
        if src.exists():
            shutil.copy2(src, dst / src.name)


def ensure_codex_catalog(model_id: str) -> None:
    """CCR catalog 若無 opencode/<id>，複製既有 opencode/ 項目格式新增。"""
    if not CODEX_CATALOG.exists():
        return
    d = json.loads(CODEX_CATALOG.read_text(encoding="utf-8"))
    wanted = "opencode/" + model_id
    models = d.get("models") or []
    if any(m.get("model") == wanted for m in models):
        return
    template = next((m for m in models if str(m.get("model", "")).startswith("opencode/")), None)
    if template is None:
        return
    new = json.loads(json.dumps(template))
    new["model"] = wanted
    new["id"] = wanted
    new["display_name"] = wanted
    models.append(new)
    d["models"] = models
    CODEX_CATALOG.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply_model(model_id: str) -> None:
    backup_configs(model_id)
    # Claude Code
    cc = json.loads(CC_SETTINGS.read_text(encoding="utf-8"))
    old_cc = cc.get("env", {}).get("ANTHROPIC_MODEL")
    cc.setdefault("env", {})["ANTHROPIC_MODEL"] = model_id
    cc["model"] = model_id
    CC_SETTINGS.write_text(json.dumps(cc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # OpenCode
    oc = json.loads(OC_SETTINGS.read_text(encoding="utf-8"))
    old_oc = oc.get("model")
    oc["model"] = "opencode-go/" + model_id
    OC_SETTINGS.write_text(json.dumps(oc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Codex (CCR managed profile)
    if CODEX_CONFIG.exists():
        txt = CODEX_CONFIG.read_text(encoding="utf-8")
        wanted = "opencode/" + model_id
        lines = []
        for line in txt.splitlines():
            if line.startswith("model = ") and not line.startswith("model_provider"):
                lines.append(f'model = "{wanted}"')
            elif line.startswith("# CCR configured model = "):
                lines.append(f"# CCR configured model = \"{wanted}\"")
            else:
                lines.append(line)
        CODEX_CONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ensure_codex_catalog(model_id)

    log(f"[switch] CC {old_cc} -> {model_id}; OpenCode {old_oc} -> opencode-go/{model_id}; Codex -> opencode/{model_id}")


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
        month_key = str(monthly.get("resetsAt", "unknown"))
        target = HEAVY_MODEL if pct >= THRESHOLD else DEFAULT_MODEL
        log(
            f"[usage] rolling={rolling.get('percent')}%({rolling.get('status')}) "
            f"weekly={weekly.get('percent')}%({weekly.get('status')}) "
            f"monthly={pct}%({monthly.get('status')}) "
            f"monthly_resets={month_key} -> target={target}"
        )

        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        if state.get("current_target") == target and state.get("month_key") == month_key:
            log(f"[skip] 維持 {target}")
            return 0

        apply_model(target)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({
            "current_target": target, "month_key": month_key,
            "monthly_percent_at_switch": pct,
            "at": datetime.now().isoformat(timespec="seconds"),
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log(f"[done] 已套用 {target}（monthly {pct}%，門檻 {THRESHOLD}%）")
        return 0
    except urllib.error.HTTPError as e:
        log(f"[error] usage API HTTP {e.code}")
        return 1
    except Exception as e:
        log(f"[error] {type(e).__name__}: {str(e)[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
