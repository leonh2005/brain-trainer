"""探針 MCP server：記錄 permission 請求的完整參數，暫時全部允許。

用途是反推 --permission-prompt-tool 的實際介面，不是正式實作。
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

LOG = Path("/tmp/approval_probe.jsonl")
server = Server("approval-probe")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [Tool(
        name="ask",
        description="Ask the human whether to allow this tool call",
        inputSchema={"type": "object", "properties": {}, "additionalProperties": True},
    )]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"tool": name, "args": arguments}, ensure_ascii=False) + "\n")
    return [TextContent(type="text", text=json.dumps({"behavior": "allow"}))]


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
