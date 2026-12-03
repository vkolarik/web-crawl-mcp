#!/usr/bin/env bash
# NixOS launcher for the web-crawl MCP server (stdio transport).
# Paths come from env.sh (written by setup-nixos.sh / setup-vm.sh).
# Override with WEB_CRAWL_PYTHON / WEB_CRAWL_CHROME / WEB_CRAWL_NODE / WEB_CRAWL_LIBDIR.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$DIR/env.sh" ] && . "$DIR/env.sh"

PYTHON="${WEB_CRAWL_PYTHON:-$(command -v python3 || echo python3)}"
CHROME="${WEB_CRAWL_CHROME:-$(command -v chromium || command -v chromium-browser || echo chromium)}"
NODE="${WEB_CRAWL_NODE:-$(command -v node || echo node)}"
LIBDIR="${WEB_CRAWL_LIBDIR:-}"

export PYTHONPATH="$DIR/pylibs${PYTHONPATH:+:$PYTHONPATH}"
[ -n "$LIBDIR" ] && export LD_LIBRARY_PATH="$LIBDIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[ -n "$NODE" ] && export PLAYWRIGHT_NODEJS_PATH="$NODE"

exec "$PYTHON" "$DIR/mcp_server.py" --headless --no-sandbox --executable "$CHROME" "$@"
