#!/usr/bin/env bash
# Nastaví web-crawl MCP server na tomto počítači.
# Použití:  ./setup.sh          (použije python3 z PATH)
#           PYTHON=/path/python3 ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
echo "== web-crawl setup =="
"$PY" --version

if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi

.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt

# --- prohlížeč -------------------------------------------------------------
have_chrome=0
[ -d "/Applications/Google Chrome.app" ] && have_chrome=1
command -v google-chrome >/dev/null 2>&1 && have_chrome=1
command -v google-chrome-stable >/dev/null 2>&1 && have_chrome=1
command -v chromium >/dev/null 2>&1 && have_chrome=1

if [ "$have_chrome" -eq 0 ]; then
  echo "Systémový Chrome nenalezen -> instaluji bundled Chromium (patchright)…"
  .venv/bin/python -m patchright install chromium
else
  echo "Systémový Chrome nalezen."
fi

echo ""
echo "Hotovo. MCP server spustíš:"
echo "  $PWD/.venv/bin/python $PWD/mcp_server.py --headless"
