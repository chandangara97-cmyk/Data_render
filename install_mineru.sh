#!/usr/bin/env bash
set -euo pipefail
PYTHON_BIN="${PYTHON_BIN:-python3.12}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3.12 is required/recommended. Install Python 3.12 and retry." >&2
  exit 1
fi
"$PYTHON_BIN" -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo "Downloading MinerU Standard models (first setup may need several GB and time)..."
mineru-kit models download --tier standard
mineru-kit models verify --tier standard
echo
echo "MinerU installation and model verification completed."
echo "Run: source .venv/bin/activate && python portal_server.py"
