#!/bin/bash
# Creates a private Python environment, including the macOS Keychain adapter.
cd "$(dirname "$0")" || exit 1

PY=""
for candidate in python3.12 python3.11 python3.13 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(not (3,10) <= sys.version_info[:2] <= (3,13))' 2>/dev/null; then
    PY="$candidate"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Please install Python 3.12 from https://www.python.org/downloads/ and run this again."
  exit 1
fi

if [ ! -f .venv/.ready-keychain ]; then
  echo "Installing Python packages..."
  "$PY" -m venv .venv && .venv/bin/pip install -r requirements.txt && touch .venv/.ready-keychain ||
    { echo "Setup failed. Check your internet connection and the error above."; exit 1; }
fi

exit 0
