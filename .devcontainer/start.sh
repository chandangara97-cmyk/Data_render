#!/usr/bin/env bash
# Runs each time the codespace starts.
cd "$(dirname "$0")/.."
export APP_HOSTS="${CODESPACE_NAME}-8765.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
PY=python; [ -x .venv/bin/python ] && PY=.venv/bin/python
setsid nohup "$PY" portal_server.py > /tmp/truescan.log 2>&1 < /dev/null &
