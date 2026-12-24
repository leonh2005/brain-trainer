#!/usr/bin/env python3
"""cmux inbox → OpenCode session 喚醒器。

每 POLL 秒檢查 cmux agent inbox 是否有 queued 訊息；有就透過
`opencode run -s <session>` 把訊息注入指定 session（喚醒該 session）。
注入成功才把訊息標 read，失敗留在 queued 下一輪重試。

設定：~/.cmuxterm/oc-wake.env（KEY=VALUE）或同名環境變數
  CMUX_WAKE_SURFACE   收件 surface，例如 surface:1000090000
  CMUX_WAKE_SESSION   OpenCode session id，例如 ses_...
  CMUX_WAKE_POLL      輪詢秒數，預設 10
"""
import json
import os
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
CONFIG = os.path.join(HOME, ".cmuxterm", "oc-wake.env")
LOG_PATH = os.path.join(HOME, ".cmuxterm", "logs", "cmux-wake.log")
CMUX = "/Applications/cmux.app/Contents/Resources/bin/cmux"
OPENCODE = os.path.join(HOME, ".opencode", "bin", "opencode")
WORKDIR = os.path.join(HOME, "CCProject")


def load_config():
    cfg = {}
    try:
        with open(CONFIG) as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                cfg[key.strip()] = value.strip().strip("\"'")
    except FileNotFoundError:
        pass
    return cfg


CFG = load_config()
SURFACE = os.environ.get("CMUX_WAKE_SURFACE") or CFG.get("CMUX_WAKE_SURFACE", "")
SESSION = os.environ.get("CMUX_WAKE_SESSION") or CFG.get("CMUX_WAKE_SESSION", "")
POLL = float(os.environ.get("CMUX_WAKE_POLL") or CFG.get("CMUX_WAKE_POLL", "10"))


def log(message):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{stamp} {message}"
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def cmux_env():
    """LaunchAgent 不在 cmux 內部啟動，需自己補上 socket 路徑。"""
    env = dict(os.environ)
    if not env.get("CMUX_SOCKET_PATH"):
        try:
            path_file = os.path.join(
                HOME, "Library", "Application Support", "cmux", "last-socket-path"
            )
            with open(path_file) as fh:
                env["CMUX_SOCKET_PATH"] = fh.read().strip()
        except OSError:
            pass
    return env


def run(args, timeout=900):
    return subprocess.run(
        args, cwd=WORKDIR, capture_output=True, text=True, timeout=timeout,
        env=cmux_env(),
    )


def session_exists(session_id):
    result = run([OPENCODE, "session", "list", "-n", "200", "--format", "json"], timeout=60)
    if result.returncode != 0:
        log(f"session list failed: {result.stderr.strip()[:200]}")
        return True  # 無法確認時不放棄，讓注入自己判斷
    try:
        sessions = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return True
    return any(s.get("id") == session_id for s in sessions)


def queued_messages():
    """列出所有 queued 訊息，再依 recipient_surface_id 過濾。

    cmux 重啟後 short ref 會變、durable id 用 --surface 又解析不到，
    所以不用 --surface，改成拉全部再自己篩。
    """
    result = run(
        [CMUX, "agent", "inbox", "--state", "queued", "--json", "--limit", "20"],
        timeout=60,
    )
    if result.returncode != 0:
        log(f"inbox failed: {result.stderr.strip()[:200]}")
        return []
    try:
        messages = json.loads(result.stdout or "{}").get("messages", [])
    except json.JSONDecodeError:
        log(f"inbox not json: {result.stdout[:200]}")
        return []
    return [m for m in messages if m.get("recipient_surface_id") == SURFACE]


def mark_read(ids):
    if not ids:
        return
    params = json.dumps({"ids": ids})
    result = run([CMUX, "rpc", "agent.message.mark_read", params], timeout=60)
    if result.returncode != 0:
        log(f"mark_read failed: {result.stderr.strip()[:200]}")


def build_prompt(msg):
    return (
        f"[cmux 訊息] 來自 {msg.get('sender_name') or 'unknown'}\n"
        f"訊息 id: {msg['id']}\n"
        "---\n"
        f"{msg.get('body', '')}\n"
        "---\n"
        "這是其他 session 透過 cmux 送來的訊息（不是 Steven 在終端打的），"
        "請處理並向 Steven 回報。要回覆對方用："
        f"cmux agent message --reply-to {msg['id']} \"<內容>\""
    )


def main():
    if not SURFACE or not SESSION:
        log("缺少 CMUX_WAKE_SURFACE 或 CMUX_WAKE_SESSION，停止")
        sys.exit(1)
    log(f"start surface={SURFACE} session={SESSION} poll={POLL}s")
    last_session_check = 0.0
    while True:
        try:
            if time.time() - last_session_check > 300:
                last_session_check = time.time()
                if not session_exists(SESSION):
                    log(f"session {SESSION} 不存在，等他重建設定（不建立新 session）")
                    time.sleep(POLL)
                    continue
            for msg in reversed(queued_messages()):  # 舊的優先
                if msg.get("sender_surface_id") == msg.get("recipient_surface_id"):
                    mark_read([msg["id"]])
                    continue
                log(f"inject {msg['id']} from {msg.get('sender_name')}")
                result = run(
                    [OPENCODE, "run", "-s", SESSION, "--auto", build_prompt(msg)],
                    timeout=1800,
                )
                if result.returncode == 0:
                    mark_read([msg["id"]])
                    log(f"injected {msg['id']} ok")
                else:
                    log(f"inject {msg['id']} failed: {result.stderr.strip()[:300]}")
        except subprocess.TimeoutExpired:
            log("opencode run timeout")
        except Exception as exc:  # 常駐程序不能因為單次錯誤死掉
            log(f"error: {exc!r}")
        time.sleep(POLL)


if __name__ == "__main__":
    main()
