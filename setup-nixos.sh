#!/usr/bin/env bash
# NixOS (channels) setup for web-crawl: install Python deps into ./pylibs,
# then write ./env.sh with the resolved paths.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
echo "== web-crawl NixOS setup (channels) =="

PYVER=$(python3 -c 'import sys; print(f"{sys.version_info.major}{sys.version_info.minor}")' 2>/dev/null || echo 312)
PKGS="python${PYVER}Packages.pip"

echo "[1/3] pip install into pylibs…"
nix-shell -p "$PKGS" --run \
  "pip install --quiet --upgrade --target='$DIR/pylibs' -r '$DIR/requirements.txt'"

echo "[2/3] resolving paths…"
PY=$(nix-shell -p "$PKGS" --run 'command -v python3' | tail -1)
CHROME=$(ls -d /nix/store/*-playwright-chromium/chrome-linux64/chrome 2>/dev/null | head -1)
if [ -z "$CHROME" ]; then
  CHROME=$(ls -d /nix/store/*-chromium-unwrapped-*/bin/chromium 2>/dev/null | head -1)
fi
NODE=$(ls -d /nix/store/*-nodejs-slim-*/bin/node 2>/dev/null | head -1)
LIBSTD=$(ls -d /nix/store/*-gcc-*-lib/lib/libstdc++.so.6 2>/dev/null | head -1)
LIBDIR=$(dirname "$LIBSTD")

if [ -z "$PY" ] || [ -z "$CHROME" ] || [ -z "$NODE" ] || [ -z "$LIBDIR" ]; then
  echo "ERROR: could not resolve paths (PY=$PY CHROME=$CHROME NODE=$NODE LIBDIR=$LIBDIR)"
  exit 1
fi

echo "[3/3] writing env.sh"
cat > "$DIR/env.sh" <<EOF
WEB_CRAWL_PYTHON=$PY
WEB_CRAWL_CHROME=$CHROME
WEB_CRAWL_NODE=$NODE
WEB_CRAWL_LIBDIR=$LIBDIR
EOF
cat "$DIR/env.sh"
echo "Done. Server: $DIR/run-nixos.sh"
