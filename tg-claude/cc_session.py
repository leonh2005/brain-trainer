"""Telegram chat 與 Claude Code session 的對應；原子寫入，壞檔視為空。"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

STATE_FILE = Path(__file__).resolve().parent / "state" / "sessions.json"


def _read() -> dict[str, str]:
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if v}


def _write(data: dict[str, str]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE_FILE.parent,
        prefix=".tmp-", delete=False)
    try:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.close()
        os.replace(handle.name, STATE_FILE)
    finally:
        if os.path.exists(handle.name):
            os.unlink(handle.name)


def get_session(chat_id: int) -> str | None:
    return _read().get(str(chat_id))


def set_session(chat_id: int, session_id: str) -> None:
    data = _read()
    data[str(chat_id)] = session_id
    _write(data)


def clear_session(chat_id: int) -> None:
    data = _read()
    if data.pop(str(chat_id), None) is not None:
        _write(data)
