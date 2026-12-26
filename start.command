#!/bin/bash
cd "$(dirname "$0")" || exit 1
bash install.sh || exit 1
exec .venv/bin/python -m ultron
