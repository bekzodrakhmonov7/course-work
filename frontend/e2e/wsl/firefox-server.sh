#!/bin/bash
# Playwright's browser server in WSL 2, which the browser tests on Windows connect to for Firefox
# (e2e/firefox-in-wsl.ts). Needs setup.sh run once. Argument: the port.
set -euo pipefail
D="$HOME/.wiki-e2e"
export PATH="$D/node/bin:/usr/bin:/bin"
LD_LIBRARY_PATH="$(cat "$D/ld_library_path")"
export LD_LIBRARY_PATH
cd "$D/pw"
exec npx playwright run-server --port "$1" --host 127.0.0.1
