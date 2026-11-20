#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

python3 - << 'PY' 2>/dev/null || python3 -m pip install --user -r requirements.txt
import PIL, requests, numpy
PY

exec python3 gui_bot.py
