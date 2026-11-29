"""權限確認的共享狀態：MCP server 建立請求，bot 輪詢後回填結果。

用 SQLite 當跨程序通道，因為 claude 是 bot 的子程序、MCP server 又是 claude 的子程序，
三者無法共享記憶體。
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "state" / "approvals.db"

PENDING = "pending"
APPROVED = "approved"
DENIED = "denied"
TIMEOUT = "timeout"


@contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS approvals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER,
        tool_name TEXT NOT NULL,
        tool_input TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at REAL NOT NULL,
        resolved_at REAL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS allow_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        tool_name TEXT NOT NULL,
        prefix TEXT NOT NULL,
        created_at REAL NOT NULL
    )""")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()  # with sqlite3.connect 只管理交易，不會關閉連線


def create(chat_id: int, tool_name: str, tool_input: str) -> int:
    with _db() as conn:
        cur = conn.execute(
            "INSERT INTO approvals (chat_id, tool_name, tool_input, created_at)"
            " VALUES (?, ?, ?, ?)",
            (chat_id, tool_name, tool_input, time.time()))
        return int(cur.lastrowid)


def wait(approval_id: int, timeout: float = 180.0) -> str:
    """阻塞等待結果；超時自動標記並回 TIMEOUT。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with _db() as conn:
            row = conn.execute(
                "SELECT status FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if row and row[0] != PENDING:
            return str(row[0])
        time.sleep(0.5)
    resolve(approval_id, TIMEOUT)
    return TIMEOUT


def resolve(approval_id: int, status: str) -> bool:
    with _db() as conn:
        cur = conn.execute(
            "UPDATE approvals SET status = ?, resolved_at = ?"
            " WHERE id = ? AND status = 'pending'",
            (status, time.time(), approval_id))
        return cur.rowcount > 0


def next_pending() -> tuple[int, str, str, float] | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT id, tool_name, tool_input, created_at FROM approvals"
            " WHERE status = 'pending' ORDER BY id LIMIT 1").fetchone()
    return tuple(row) if row else None


def latest_pending() -> tuple[int, str, str, float] | None:
    """bot 判斷「這則訊息是不是在回答權限詢問」用。"""
    return next_pending()


def recent(limit: int = 5) -> list[tuple]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT id, tool_name, status, created_at FROM approvals"
            " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [tuple(r) for r in rows]


# ── 永久允許規則 ──────────────────────────────────────────────
# 粒度刻意保守：Bash 只取指令的第一個詞（rm / git / python3），
# 所以允許 `rm -f /tmp/x` 之後，`rm -rf ~/` 也會被放行 —— 使用者按 ALL 時就是接受這件事。

def _prefix(tool_name: str, tool_input: str) -> str:
    """Bash 取第一個詞當識別；其他工具用空字串（代表整個工具）。"""
    if tool_name != "Bash":
        return ""
    try:
        data = json.loads(tool_input)
    except ValueError:
        return ""
    command = str(data.get("command") or "").strip()
    return command.split()[0] if command else ""


def find_rule(chat_id: int, tool_name: str, tool_input: str) -> bool:
    prefix = _prefix(tool_name, tool_input)
    with _db() as conn:
        row = conn.execute(
            "SELECT 1 FROM allow_rules"
            " WHERE chat_id = ? AND tool_name = ? AND prefix = ?",
            (chat_id, tool_name, prefix)).fetchone()
    return row is not None


def add_rule(chat_id: int, tool_name: str, tool_input: str) -> str:
    """回傳規則的人類可讀描述。"""
    prefix = _prefix(tool_name, tool_input)
    with _db() as conn:
        conn.execute(
            "INSERT INTO allow_rules (chat_id, tool_name, prefix, created_at)"
            " VALUES (?, ?, ?, ?)",
            (chat_id, tool_name, prefix, time.time()))
    return f"{tool_name}:{prefix}" if prefix else tool_name


def clear_rules(chat_id: int) -> int:
    with _db() as conn:
        cur = conn.execute("DELETE FROM allow_rules WHERE chat_id = ?", (chat_id,))
        return cur.rowcount


def list_rules(chat_id: int) -> list[str]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT tool_name, prefix FROM allow_rules"
            " WHERE chat_id = ? ORDER BY id", (chat_id,)).fetchall()
    return [f"{t}:{p}" if p else str(t) for t, p in rows]
