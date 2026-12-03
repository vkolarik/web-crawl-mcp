#!/usr/bin/env bash
# NixOS VM (flakes) setup: pip install into ./pylibs, then write ./env.sh.
# Use this when your NixOS has flakes (no working <nixpkgs> channel).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
echo "== web-crawl NixOS setup (flakes) =="

PYVER=$(python3 -c 'import sys; print(f"{sys.version_info.major}{sys.version_info.minor}")')
PKGS="python${PYVER}Packages.pip"
echo "[1/2] pip install into pylibs (nixpkgs#$PKGS)…"
nix shell "nixpkgs#$PKGS" --command pip install --quiet --upgrade --target="$DIR/pylibs" -r "$DIR/requirements.txt"

echo "[2/2] writing env.sh"
PY=/run/current-system/sw/bin/python3
CHROME=/run/current-system/sw/bin/chromium
NODE=/run/current-system/sw/bin/node
LIBSTD=$(ls -d /nix/store/*-gcc-*-lib/lib/libstdc++.so.6 2>/dev/null | head -1)
LIBDIR=$(dirname "$LIBSTD")

cat > "$DIR/env.sh" <<EOF
WEB_CRAWL_PYTHON=$PY
WEB_CRAWL_CHROME=$CHROME
WEB_CRAWL_NODE=$NODE
WEB_CRAWL_LIBDIR=$LIBDIR
EOF
cat "$DIR/env.sh"
echo "Done. Server: $DIR/run-nixos.sh"
