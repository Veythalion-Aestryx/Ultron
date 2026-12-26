#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ]; then echo 'Run this installer on a Mac.'; exit 1; fi
export PATH="/Library/Frameworks/Python.framework/Versions/3.12/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONNOUSERSITE=1
unset OPENAI_API_KEY PYTHONPATH PYTHONHOME
DEST="$HOME/Applications/Ultron 3.3.app"
if [ -e "$DEST" ]; then
  echo 'Ultron 3.3.app already exists. Quit it and move it out of your Applications folder before retrying. Your settings are stored separately.'
  exit 1
fi
PY=''
for p in python3.12 python3.11 python3.13 python3; do
  if command -v "$p" >/dev/null && "$p" -c 'import sys;sys.exit(not (3,11)<=sys.version_info[:2]<=(3,13))'; then PY=$p; break; fi
done
if [ -z "$PY" ]; then echo 'Install Python 3.12 from python.org first.'; exit 1; fi
echo '1/3  Preparing the desktop build. Keep this window open.'
"$PY" -m venv .desktop-build
.desktop-build/bin/python -m pip install --upgrade pip
.desktop-build/bin/python -m pip install -r desktop-requirements.txt
.desktop-build/bin/python -c 'import AppKit, WebKit, Quartz, sounddevice, faster_whisper, keyring.backends.macOS'
echo '2/3  Building Ultron.app for this Mac…'
.desktop-build/bin/python -m PyInstaller --noconfirm --clean --log-level WARN Ultron.spec
/usr/bin/plutil -lint dist/Ultron.app/Contents/Info.plist
test -x dist/Ultron.app/Contents/MacOS/Ultron
test -f dist/Ultron.app/Contents/Resources/ultron/web/index.html
echo 'Checking the bundled certificate file...'
dist/Ultron.app/Contents/MacOS/Ultron --check-certificates || { echo 'Certificate check failed before installation.'; exit 1; }
echo '3/3  Installing in your personal Applications folder…'
mkdir -p "$HOME/Applications"
/usr/bin/ditto dist/Ultron.app "$DEST"
"$DEST/Contents/MacOS/Ultron" --check-certificates || { echo 'Installed certificate check failed. Do not launch this copy.'; exit 1; }
echo 'Certificate check passed.'
echo "Installed: $DEST. Double-click the selected app in Finder."
/usr/bin/open -R "$DEST"
