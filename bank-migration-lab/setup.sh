#!/usr/bin/env bash
# Installs everything the lab needs into this folder (.venv and .tools). Needs: python3, uv or pip, node/npm,
# PostgreSQL 16 server binaries and redis-server on the machine.
set -euo pipefail
cd "$(dirname "$0")"
if command -v uv >/dev/null; then uv venv .venv -q; uv pip install -q -p .venv -r requirements.txt
else python3 -m venv .venv; .venv/bin/pip install -q -r requirements.txt; fi
mkdir -p .tools/bin
[ -x .tools/bin/bicep ] || { curl -sSL -o .tools/bin/bicep https://github.com/Azure/bicep/releases/latest/download/bicep-linux-x64; chmod +x .tools/bin/bicep; }
[ -x .tools/azurite/node_modules/.bin/azurite ] || npm install --silent --prefix .tools/azurite azurite
echo "setup complete"
