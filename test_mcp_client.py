#!/usr/bin/env python3
"""Rychlý stdio klient pro ověření web-crawl MCP serveru."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "bin" / "python"


async def main():
    params = StdioServerParameters(
        command=str(PY),
        args=[str(ROOT / "mcp_server.py"), "--headless"],
        cwd=str(ROOT),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            init = await s.initialize()
            print("serverInfo:", getattr(getattr(init, "serverInfo", None), "name", init))
            tools = await s.list_tools()
            names = [t.name for t in tools.tools]
            print(f"tools ({len(names)}):")
            for n in names:
                print("  -", n)

            r = await s.call_tool("browser_navigate", {"url": "https://example.com"})
            txt = r.content[0].text if r.content else ""
            print("\n[navigate] ->", txt[:600].replace("\n", " | "))

            r = await s.call_tool("browser_snapshot", {})
            txt = r.content[0].text if r.content else ""
            print("\n[snapshot] ->", txt[:400].replace("\n", " | "))

            r = await s.call_tool("browser_probe", {})
            txt = r.content[0].text if r.content else ""
            print("\n[probe] ->", txt[:500].replace("\n", " | "))

            await s.call_tool("browser_close", {})


if __name__ == "__main__":
    asyncio.run(main())
