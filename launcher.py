"""ASIPortal.exe: first run installs Python packages, later runs just start the portal."""
import getpass, hashlib, os, shutil, socket, subprocess, sys, threading, time, webbrowser

HOME = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "ASIPortal")
APP, VENV = os.path.join(HOME, "app"), os.path.join(HOME, "venv")
SOURCE = os.path.join(getattr(sys, "_MEIPASS", ""), "app") if getattr(sys, "frozen", False) \
    else os.path.dirname(os.path.abspath(__file__))

def system_python():
    for cmd in (["py", "-3.12"], ["py", "-3.11"], ["py", "-3.10"], ["python"]):
        try:
            test = "import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 12))"
            if subprocess.run(cmd + ["-c", test], capture_output=True).returncode == 0: return cmd
        except OSError: pass
    raise SystemExit("Install Python 3.12 from python.org (tick 'Add to PATH'), then run this again.")

def main():
    # saved unit files live in APP/data/results and are never overwritten
    shutil.copytree(SOURCE, APP, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("results", "samples", ".git*", "__pycache__", "android"))
    python = sys.executable
    if not os.environ.get("ASI_SKIP_INSTALL"):
        python = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")
        need = os.path.join(APP, "requirements.txt")
        stamp, mark = hashlib.sha256(open(need, "rb").read()).hexdigest(), os.path.join(HOME, "installed")
        if not os.path.exists(mark) or open(mark).read() != stamp:
            print("First run: installing packages. This is large and can take a long time.")
            if not os.path.exists(python): subprocess.check_call(system_python() + ["-m", "venv", VENV])
            subprocess.check_call([python, "-m", "pip", "install", "-r", need])
            with open(mark, "w") as f: f.write(stamp)
    env = dict(os.environ)
    if "--phone" in sys.argv:
        env["ASI_HOST"] = "0.0.0.0"
        env["ASI_PASSWORD"] = env.get("ASI_PASSWORD") or getpass.getpass("Choose a password (8+ characters): ")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try: s.connect(("8.8.8.8", 80)); print(f"On the phone open http://{s.getsockname()[0]}:8766  (user: asi)")
            except OSError: print("No network found.")
    else:
        env.pop("ASI_HOST", None); env.pop("ASI_PASSWORD", None)
    server = subprocess.Popen([python, "server.py"], cwd=APP, env=env)
    time.sleep(3)
    if server.poll() is None and not os.environ.get("ASI_NO_BROWSER"):
        webbrowser.open("http://127.0.0.1:8766")
    server.wait()

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: pass
    except (Exception, SystemExit) as e:
        print("Could not start:", e)
        if getattr(sys, "frozen", False): input("Press Enter to close.")
