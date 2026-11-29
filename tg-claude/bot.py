#!/usr/bin/env python3
"""Telegram ↔ Claude Code 橋接：訊息進來跑一回合 claude -p，結果回傳。

危險操作由 approval MCP server 攔下，經 SQLite 轉到這裡問使用者。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import time

import cc_approval
import cc_runner
import cc_session
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, MessageHandler, filters

# 只讓自己的 logger 走 INFO：httpx 的 INFO 會把 bot token 完整印進 log
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("tg-claude")
log.setLevel(logging.INFO)

TELEGRAM_TOKEN = open(os.path.expanduser("~/CCProject/.secrets/tgclaude_token.txt")).read().strip()
ALLOWED_CHAT_ID = 7556217543

# 每個 chat 一把鎖：同時只跑一回合，避免兩個 claude 互踩同一個工作目錄
_locks: dict[int, asyncio.Lock] = {}

# 已經發過詢問的 approval id，避免同一筆重複推播
_notified: set[int] = set()

APPROVE_WORDS = {"ok", "okay", "y", "yes", "好", "是", "放行", "允許", "可以", "確認"}
ALLOW_ALL_WORDS = {"all", "always", "全部", "永久", "總是", "一律", "都允許"}
DENY_WORDS = {"no", "n", "否", "不", "拒絕", "取消", "不要", "停"}

# Watchdog A：15 分鐘滾動視窗內的網路錯誤次數（稀疏失敗也要能累積）
ERROR_WINDOW = 900.0
ERROR_THRESHOLD = 10
_error_times: list[float] = []

# Watchdog B：DNS 主動探測。polling 在 DNS 卡死時可能不拋錯，只有這裡看得到
DNS_CHECK_INTERVAL = 300.0
DNS_HOST = "api.telegram.org"

APPROVAL_POLL = 1.0
MESSAGE_LIMIT = 4000

# 背景 task 必須保留 reference，否則可能被 GC 回收
_bg_tasks: set[asyncio.Task] = set()


def _chunk(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    return [text[i:i + limit] for i in range(0, len(text), limit)]


async def _reply(update: Update, text: str) -> None:
    """先試 Markdown，失敗退回純文字；長訊息自動分段。"""
    for piece in _chunk(text):
        try:
            await update.message.reply_text(piece, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(piece)


def _format_approval(tool_name: str, tool_input_raw: str) -> str:
    try:
        data = json.loads(tool_input_raw)
    except ValueError:
        data = {}
    if tool_name == "Bash":
        command = str(data.get("command") or "")
        desc = str(data.get("description") or "")
        body = f"```\n{command[:900]}\n```"
        if desc:
            body = f"{desc}\n{body}"
    else:
        body = json.dumps(data, ensure_ascii=False, indent=1)[:900]
    return (f"🔐 需要確認：{tool_name}\n\n{body}\n\n"
            f"OK 放行一次　|　NO 拒絕　|　ALL 本對話不再問\n"
            f"（{int(cc_approval_wait())} 秒內沒回會自動拒絕）")


def cc_approval_wait() -> float:
    try:
        return float(os.environ.get("APPROVAL_TIMEOUT", "180"))
    except ValueError:
        return 180.0


async def _try_answer_approval(update: Update, user_text: str) -> bool:
    """這則訊息是不是在回答權限詢問？是的話處理掉並回 True。"""
    lowered = user_text.strip().lower()
    remember = lowered in ALLOW_ALL_WORDS
    if remember or lowered in APPROVE_WORDS:
        status = cc_approval.APPROVED
    elif lowered in DENY_WORDS:
        status = cc_approval.DENIED
    else:
        return False

    row = await asyncio.to_thread(cc_approval.next_pending)
    if not row:
        return False
    aid, tool_name, tool_input = int(row[0]), row[1], row[2]
    if not await asyncio.to_thread(cc_approval.resolve, aid, status):
        return False
    _notified.discard(aid)

    if remember and status == cc_approval.APPROVED:
        rule = await asyncio.to_thread(
            cc_approval.add_rule, update.effective_chat.id, tool_name, tool_input)
        await update.message.reply_text(f"✅ 已放行，之後「{rule}」不再詢問")
    elif status == cc_approval.APPROVED:
        await update.message.reply_text("✅ 已放行")
    else:
        await update.message.reply_text("🚫 已拒絕")
    return True


async def approval_watcher(app) -> None:
    """輪詢 pending 請求並推播，直到使用者回答或逾時。"""
    while True:
        await asyncio.sleep(APPROVAL_POLL)
        try:
            row = await asyncio.to_thread(cc_approval.next_pending)
        except Exception:
            log.exception("讀取 approval 失敗")
            continue
        if not row:
            continue
        aid, tool_name, tool_input, _created = row
        if aid in _notified:
            continue
        _notified.add(aid)
        try:
            await app.bot.send_message(
                chat_id=ALLOWED_CHAT_ID,
                text=_format_approval(tool_name, tool_input),
            )
        except Exception:
            log.exception("發送權限詢問失敗")
            _notified.discard(aid)
        else:
            log.info("權限詢問已送出：%s #%d", tool_name, aid)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id != ALLOWED_CHAT_ID:
        return
    user_text = (update.message.text or "").strip()
    if not user_text:
        return

    # 有待確認的權限請求時，先看這則是不是在回答它
    if await _try_answer_approval(update, user_text):
        return

    lock = _locks.setdefault(chat_id, asyncio.Lock())
    if lock.locked():
        await update.message.reply_text("⏳ 上一則還在處理，請等它結束")
        return

    async with lock:
        session_id = cc_session.get_session(chat_id)
        await update.message.reply_text("⏳ 處理中…")
        started = time.monotonic()
        try:
            result = await asyncio.to_thread(
                cc_runner.run, user_text, session_id,
                extra_args=cc_runner.PERMISSION_ARGS,
            )
        except Exception as exc:
            log.exception("呼叫 claude 失敗")
            await update.message.reply_text(f"❌ 呼叫失敗：{type(exc).__name__}: {exc}")
            return

        elapsed = time.monotonic() - started
        if result.session_id and result.session_id != session_id:
            cc_session.set_session(chat_id, result.session_id)

        if not result.ok:
            detail = result.error or result.text or "未知錯誤"
            await _reply(update, f"❌ 執行失敗（{elapsed:.0f}s）\n\n{detail}")
            return

        body = result.text.strip() or "（沒有輸出）"
        if elapsed >= 30:
            body += f"\n\n（耗時 {elapsed:.0f} 秒）"
        await _reply(update, body)


HELP_TEXT = """🤖 Claude Code 遠端

直接傳訊息就會執行。它看得到 ~/CCProject，能讀寫檔案、跑指令、查網路。
對話會延續，它記得前面講過什麼。

【權限確認】
要動檔案或跑指令時會問你：
  OK   → 這次放行
  NO   → 拒絕
  ALL  → 同類指令以後不再問
（180 秒沒回自動拒絕）

【指令】
/help        這份說明
/new         開新對話，同時清掉 ALL 記住的規則
/status      看 session、已允許的指令、最近 5 筆請求
/clearallow  只清 ALL 規則，保留對話

【提醒】
• ALL 的記憶粒度是「指令的第一個詞」，允許 rm 等於所有 rm 都放行
• 覺得放太寬就 /clearallow
• 太久沒用可以 /new 開新局"""


async def handle_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id != ALLOWED_CHAT_ID:
        return
    await update.message.reply_text(HELP_TEXT)


async def handle_new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id != ALLOWED_CHAT_ID:
        return
    cc_session.clear_session(chat_id)
    cleared = await asyncio.to_thread(cc_approval.clear_rules, chat_id)
    note = f"（同時清掉 {cleared} 條允許規則）" if cleared else ""
    await update.message.reply_text(f"✅ 已開新對話。下一則訊息會建立全新 session。{note}")


async def handle_clearallow(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id != ALLOWED_CHAT_ID:
        return
    cleared = await asyncio.to_thread(cc_approval.clear_rules, chat_id)
    await update.message.reply_text(f"✅ 已清除 {cleared} 條允許規則")


async def handle_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id != ALLOWED_CHAT_ID:
        return
    sid = cc_session.get_session(chat_id)
    lines = [f"session: {sid or '（尚未建立）'}"]
    rules = await asyncio.to_thread(cc_approval.list_rules, chat_id)
    if rules:
        lines.append("已允許：" + "、".join(rules))
    history = await asyncio.to_thread(cc_approval.recent, 5)
    if history:
        lines.append("\n最近的權限請求：")
        for aid, tool_name, status, created in history:
            stamp = time.strftime("%H:%M:%S", time.localtime(created))
            lines.append(f"  #{aid} {stamp} {tool_name} → {status}")
    await update.message.reply_text("\n".join(lines))


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    from telegram.error import Conflict

    if isinstance(context.error, Conflict):
        # 雙開衝突：重啟解決不了，不計入 watchdog
        log.warning("Conflict 衝突，等待後重試…")
        await asyncio.sleep(5)
        return

    now = time.monotonic()
    _error_times.append(now)
    while _error_times and now - _error_times[0] > ERROR_WINDOW:
        _error_times.pop(0)
    log.error("錯誤（近 %.0f 分鐘 %d 次）: %s",
              ERROR_WINDOW / 60, len(_error_times), context.error)

    if len(_error_times) >= ERROR_THRESHOLD:
        log.error("錯誤過於密集，結束進程讓 LaunchAgent 重啟")
        # 刻意用 os._exit：目的就是強制乾淨重啟，sys.exit 在 async handler 內不保證生效
        os._exit(1)


async def dns_watchdog() -> None:
    """DNS 卡死時 polling 不一定拋錯，這裡主動探測。"""
    while True:
        await asyncio.sleep(DNS_CHECK_INTERVAL)
        try:
            socket.getaddrinfo(DNS_HOST, 443)
        except socket.gaierror as exc:
            log.error("DNS 解析失敗（%s）：%s，結束進程重啟", DNS_HOST, exc)
            os._exit(1)


async def _post_init(app) -> None:
    for coro in (dns_watchdog(), approval_watcher(app)):
        task = asyncio.create_task(coro)
        _bg_tasks.add(task)
        task.add_done_callback(_bg_tasks.discard)


async def _post_shutdown(app) -> None:
    """取消背景 task，否則 Python 退出時會印 'Task was destroyed but it is pending'。"""
    for task in list(_bg_tasks):
        task.cancel()
    _bg_tasks.clear()


if __name__ == "__main__":
    app = (ApplicationBuilder()
           .token(TELEGRAM_TOKEN)
           .post_init(_post_init)
           .post_shutdown(_post_shutdown)
           .build())
    app.add_handler(MessageHandler(filters.Regex(r'^/(help|start)\b'), handle_help))
    app.add_handler(MessageHandler(filters.Regex(r'^/new\b'), handle_new))
    app.add_handler(MessageHandler(filters.Regex(r'^/status\b'), handle_status))
    app.add_handler(MessageHandler(filters.Regex(r'^/clearallow\b'), handle_clearallow))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_error_handler(error_handler)
    log.info("Bot 啟動中…")
    app.run_polling(drop_pending_updates=True)
