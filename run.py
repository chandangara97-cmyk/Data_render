import os, sys
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
name = os.environ.get("CODESPACE_NAME")
if name:
    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
    os.environ["APP_HOSTS"] = f"{name}-8765.{domain}"
    print(f"Open: https://{name}-8765.{domain}", flush=True)
venv = root / ".venv/bin/python"
python = str(venv) if venv.exists() else sys.executable
os.execv(python, [python, "portal_server.py"])
