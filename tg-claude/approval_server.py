"""MCP permission server：把 Claude Code 的權限請求轉給 Telegram bot 等使用者回答。

由 claude 以 stdio 子程序啟動；與 bot 之間靠 SQLite 溝通。
"""
from __future__ import annotations

import asyncio
import json
import os

import cc_approval
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

CHAT_ID = int(os.environ.get("TG_CHAT_ID", "7556217543"))
WAIT_SECONDS = float(os.environ.get("APPROVAL_TIMEOUT", "180"))

server = Server("approval")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [Tool(
        name="ask",
        description="Ask the human whether to allow this tool call",
        inputSchema={"type": "object", "properties": {}, "additionalProperties": True},
    )]


def _result(payload: dict) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload))]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    tool_name = str(arguments.get("tool_name") or "")
    tool_input = arguments.get("input") or {}
    payload = json.dumps(tool_input, ensure_ascii=False)

    # 選擇題在純文字介面問不出答案，改成請它直接描述
    if tool_name == "AskUserQuestion":
        return _result({
            "behavior": "deny",
            "message": "這裡是純文字介面，無法回答選擇題。"
                       "請直接把問題寫成一般句子，並在句子裡說明你打算做什麼。",
        })

    # 使用者先前按過 ALL 的指令類型，直接放行不再問
    if cc_approval.find_rule(CHAT_ID, tool_name, payload):
        return _result({"behavior": "allow"})

    approval_id = cc_approval.create(CHAT_ID, tool_name, payload)
    status = await asyncio.to_thread(cc_approval.wait, approval_id, WAIT_SECONDS)

    if status == cc_approval.APPROVED:
        return _result({"behavior": "allow"})
    if status == cc_approval.TIMEOUT:
        message = "使用者沒有在時限內回應。請停在目前進度並回報你打算做什麼。"
    else:
        message = "使用者拒絕了這個操作。不要重試，改用其他方式或在回覆中說明。"
    return _result({"behavior": "deny", "message": message})


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
