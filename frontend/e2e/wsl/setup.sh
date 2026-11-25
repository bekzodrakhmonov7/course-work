#!/bin/bash
# Once, inside the WSL 2 distribution that runs Firefox for the browser tests (README, "The browser tests"):
#
#   wsl -d Ubuntu -- bash frontend/e2e/wsl/setup.sh 1.65.1     (the version of @playwright/test in package.json)
#
# A Linux Node, Playwright of that version with its Firefox, and the one library a bare Ubuntu lacks for it
# (libasound), taken out of Ubuntu's package without installing it. All under ~/.wiki-e2e; nothing is installed
# system-wide and no sudo is needed.
set -euo pipefail
VERSION="$1"
NODE=v22.20.0
D="$HOME/.wiki-e2e"
mkdir -p "$D" && cd "$D"
if [ ! -d node ]; then
  curl -fsSL "https://nodejs.org/dist/$NODE/node-$NODE-linux-x64.tar.xz" | tar -xJ
  mv "node-$NODE-linux-x64" node
fi
export PATH="$D/node/bin:/usr/bin:/bin"
mkdir -p pw && cd pw
[ -f package.json ] || npm init -y >/dev/null
npm install --no-audit --no-fund "@playwright/test@$VERSION" >/dev/null
npx playwright install firefox
cd "$D"
mkdir -p deb && (cd deb && apt-get download libasound2t64)
dpkg-deb -x deb/libasound2t64_*.deb root
echo "$D/$(dirname "$(cd "$D" && find root -name libasound.so.2 | head -1)")" > ld_library_path
echo "Ready: Playwright $VERSION and its Firefox in $D"
