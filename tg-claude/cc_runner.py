"""呼叫 claude CLI 跑單一回合；用 stream-json 偵測卡死。"""
from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

WORKDIR = Path.home() / "CCProject"


def _find_claude() -> str:
    """LaunchAgent 不載入 shell 的 PATH，先找已知安裝位置再退回 PATH 查找。

    which claude 在互動 shell 可能指向 cmux 的臨時 shim（路徑含 session UUID），
    那種路徑不能寫死。
    """
    for candidate in (
        Path.home() / ".local" / "bin" / "claude",
        Path.home() / ".claude" / "local" / "claude",
        Path("/opt/homebrew/bin/claude"),
        Path("/usr/local/bin/claude"),
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("claude") or "claude"


CLAUDE_BIN = _find_claude()
DEFAULT_TIMEOUT = 900.0
DEFAULT_IDLE = 180.0

# 權限確認：預設模式（每個工具都要問）＋ 把詢問導到自家 MCP server，
# 由它透過 bot 問使用者。不能留 bypassPermissions，否則等於沒有確認。
_HERE = Path(__file__).resolve().parent
PERMISSION_ARGS: list[str] = [
    "--permission-mode", "default",
    "--mcp-config", str(_HERE / "approval.mcp.json"),
    "--permission-prompt-tool", "mcp__approval__ask",
]


@dataclass
class Result:
    ok: bool
    text: str
    session_id: str | None = None
    error: str | None = None


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except OSError:
        pass


def run(prompt: str, session_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT, idle_timeout: float = DEFAULT_IDLE,
        extra_args: list[str] | None = None) -> Result:
    """跑一次 claude -p，回傳最後一個 result 事件。

    idle_timeout：連續這麼多秒沒有新輸出就視為卡死（例如卡在等權限回答）。
    """
    args = [CLAUDE_BIN, "-p", prompt, "--output-format", "stream-json", "--verbose"]
    if session_id:
        args.extend(["--resume", session_id])
    if extra_args:
        args.extend(extra_args)

    try:
        proc = subprocess.Popen(
            args, cwd=str(WORKDIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1, start_new_session=True,
        )
    except OSError as exc:
        return Result(False, "", None, f"無法啟動 claude：{exc}")

    events: queue.Queue[str | None] = queue.Queue()
    stderr_chunks: list[str] = []

    def _read_stdout() -> None:
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                events.put(line)
        finally:
            events.put(None)

    def _read_stderr() -> None:
        try:
            for line in proc.stderr:  # type: ignore[union-attr]
                stderr_chunks.append(line)
        except Exception:
            pass

    threading.Thread(target=_read_stdout, daemon=True).start()
    threading.Thread(target=_read_stderr, daemon=True).start()

    deadline = time.monotonic() + timeout
    last_event = time.monotonic()
    final: dict | None = None

    while True:
        remaining_idle = idle_timeout - (time.monotonic() - last_event)
        remaining_total = deadline - time.monotonic()
        if remaining_idle <= 0:
            _kill_tree(proc)
            return Result(False, "", None, f"閒置超過 {idle_timeout:.0f} 秒")
        if remaining_total <= 0:
            _kill_tree(proc)
            return Result(False, "", None, f"總時長超過 {timeout:.0f} 秒")

        try:
            line = events.get(timeout=min(remaining_idle, remaining_total, 1.0))
        except queue.Empty:
            continue
        if line is None:
            break

        last_event = time.monotonic()
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except ValueError:
            continue
        if event.get("type") == "result":
            final = event

    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)

    if final is None:
        tail = "".join(stderr_chunks)[-300:]
        return Result(False, "", None, f"沒有 result 事件（exit {proc.returncode}）{tail}")

    is_error = bool(final.get("is_error"))
    return Result(
        ok=not is_error,
        text=str(final.get("result") or ""),
        session_id=final.get("session_id"),
        error=str(final.get("result") or "unknown") if is_error else None,
    )
