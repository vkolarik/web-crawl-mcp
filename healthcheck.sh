#!/usr/bin/env bash
# Zdravotní kontrola: spustí MCP server a projde pár nástrojů.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$DIR/env.sh" ] && . "$DIR/env.sh"
export WEB_CRAWL_DIR="$DIR"
export PYTHONPATH="$DIR/pylibs${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="${WEB_CRAWL_LIBDIR:-}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export WEB_CRAWL_PYTHON WEB_CRAWL_CHROME WEB_CRAWL_NODE WEB_CRAWL_LIBDIR
"$WEB_CRAWL_PYTHON" - <<'PYCODE'
import asyncio, os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    d = os.environ["WEB_CRAWL_DIR"]
    params = StdioServerParameters(command="bash", args=[os.path.join(d, "run-nixos.sh")])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            print("SERVER_NAME:", init.server_info.name)
            tools = await s.list_tools()
            print("TOOLS:", len(tools.tools))
            res = await s.call_tool("browser_navigate", {"url": "https://example.com"})
            print("NAV:", (res.content[0].text if res.content else "")[:140].replace("\n", " | "))
            res = await s.call_tool("browser_probe", {})
            print("PROBE:", (res.content[0].text if res.content else "")[:260].replace("\n", " | "))
            res = await s.call_tool("browser_take_screenshot", {"full_page": False})
            img = [c for c in res.content if getattr(c, "type", "") == "image"]
            print("SCREENSHOT_IMAGE:", bool(img), len(img[0].data) if img else 0)
            await s.call_tool("browser_close", {})

asyncio.run(main())
PYCODE
